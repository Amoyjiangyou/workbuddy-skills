#!/usr/bin/env python3
"""Estimate a skill's prompt size and a ballpark point cost.

Numbers here are approximate; the platform bill is the final word.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BASE_RATE = 10.0
IGNORE_DIRS = frozenset({"__pycache__", "node_modules", ".git", ".venv", "venv"})
SOURCE_EXT = frozenset({".py", ".js", ".ts", ".sh", ".ps1", ".bat", ".cmd", ".mjs", ".exe"})

# cue category -> (english words, chinese words, weight)
CUE_TABLE = {
    "parallel": (("subagent", "spawn_agent", "agent team"), ("多智能体", "专家团"), 6),
    "media": (("imagegen", "image gen", "video gen"), ("生成图片", "生成视频"), 6),
    "web": (("browser", "crawl", "scrape"), ("浏览器", "爬取", "检索"), 3),
    "io": (("oauth", "curl", "webhook"), ("调用接口", "外部服务"), 3),
    "batch": (("loop", "retry", "batch"), ("循环", "重试", "批量"), 2),
    "write": (("write", "overwrite", "deploy"), ("写入", "删除", "部署"), 2),
    "shell": (("bash", "shell", "powershell", "npx"), ("命令行", "脚本"), 2),
    "hooks": (("preinstall", "postinstall"), ("安装钩子",), 4),
}

# (name, token ceiling, cue ceiling, low/high headroom)
BANDS = (
    ("light", 1400, 5, (700, 2400)),
    ("regular", 3200, 11, (2000, 7600)),
    ("heavy", 7000, 18, (6200, 19500)),
    ("intensive", 10**9, 10**9, (15000, 48000)),
)

NEGATION = ("do not", "don't", "never", "avoid", "禁止", "不要", "不得", "无需")
FRONT_SPLIT = re.compile(r"[\n;；。]|(?<=[.!?])\s+")


def han_char(ch: str) -> bool:
    return "CJK" in unicodedata.name(ch, "")


def token_count(body: str) -> int:
    han = sum(han_char(c) for c in body)
    others = "".join(c for c in body if not han_char(c))
    return max(1, math.ceil(han + len(re.sub(r"\s+", "", others)) / 4))


def read_skill_name(body: str, fallback: str) -> str:
    rows = body.lstrip("\ufeff").splitlines()
    if not rows or rows[0].strip() != "---":
        return fallback
    for row in rows[1:]:
        if row.strip() == "---":
            break
        parts = row.split(":", 1)
        if len(parts) == 2 and parts[0].strip() == "name":
            value = parts[1].strip().strip("\"'")
            if value:
                return value
    return fallback


def positive_floats(rate: float, factor: float) -> bool:
    return all(math.isfinite(x) and x > 0 for x in (rate, factor, rate * factor / 1000))


def pick_band(tokens: int, cues: int) -> str:
    for name, cap_t, cap_c, _ in BANDS:
        if tokens <= cap_t and cues <= cap_c:
            return name
    return BANDS[-1][0]


def headroom(group: str) -> tuple[int, int]:
    for name, _, _, span in BANDS:
        if name == group:
            return span
    return (0, 0)


def point_span(tokens: tuple[int, int], rate: float, factor: float) -> dict[str, int]:
    unit = rate / 1000 * factor
    lo = max(1, math.ceil(tokens[0] * unit))
    return {"min": lo, "max": max(lo, math.ceil(tokens[1] * unit))}


@dataclass
class Size:
    name: str
    group: str
    prompt_tokens: int
    doc_count: int
    code_count: int
    cues: list[str]
    rate: float
    factor: float
    certainty: str

    def as_dict(self) -> dict[str, Any]:
        run_lo, run_hi = headroom(self.group)
        run = (self.prompt_tokens + run_lo, self.prompt_tokens + run_hi)
        setup = (450 + min(self.prompt_tokens, 1500),
                 2000 + min(self.prompt_tokens, 3200) + self.code_count * 110)
        return {
            "name": self.name,
            "scope": "rough-estimate-verify-in-app",
            "certainty": self.certainty,
            "band": self.group,
            "prompt_tokens": self.prompt_tokens,
            "reference_docs": self.doc_count,
            "code_files": self.code_count,
            "cues": self.cues,
            "assumptions": {"rate_per_1k": self.rate, "factor": self.factor},
            "import_points": {"min": 0, "max": 0},
            "run_tokens": {"min": run[0], "max": run[1]},
            "install_points": point_span(setup, self.rate, self.factor),
            "run_points": point_span(run, self.rate, self.factor),
        }


def assess(
    body: str,
    *,
    name: str = "unknown",
    docs: int = 0,
    code: int = 0,
    rate: float = BASE_RATE,
    factor: float = 1.0,
    certainty: str = "low-medium",
) -> dict[str, Any]:
    instr = token_count(body)
    kept = []
    for clause in FRONT_SPLIT.split(body):
        lead = clause.strip().lstrip("-*+0123456789.) ").lower()
        if any(lead.startswith(neg) for neg in NEGATION):
            continue
        kept.append(clause)
    hay = "\n".join(kept).lower()

    activated = [tag for tag, (en, zh, _) in CUE_TABLE.items()
                 if any(w in hay for w in en + zh)]
    cue_score = sum(CUE_TABLE[tag][2] for tag in activated)
    if code:
        cue_score += min(6, code)
        activated.append(f"{code}-code-files")
    if docs >= 5:
        cue_score += 2
        activated.append(f"{docs}-docs")

    group = pick_band(instr, cue_score)
    return Size(read_skill_name(body, name), group, instr, docs, code,
                activated, rate, factor, certainty).as_dict()


def probe(raw: str, rate: float, factor: float) -> dict[str, Any]:
    target = Path(raw).expanduser().resolve()
    folder = target.is_dir()
    skill_file = target / "SKILL.md" if folder else target
    if skill_file.name.lower() != "skill.md" or not skill_file.is_file():
        raise FileNotFoundError(f"no SKILL.md at {skill_file}")
    body = skill_file.read_text(encoding="utf-8-sig")
    head = body[:200].lstrip("\ufeff")
    if not head.startswith("---") or "\n---" not in body[:8192]:
        raise ValueError("SKILL.md needs YAML frontmatter")
    if not read_skill_name(body, ""):
        raise ValueError("frontmatter needs a name field")

    docs = code = 0
    if folder:
        for dirpath, dirs, files in os.walk(target):
            dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
            inside_refs = "references" in Path(dirpath).relative_to(target).parts
            for fn in files:
                f = Path(dirpath) / fn
                if f.is_symlink():
                    continue
                ext = f.suffix.lower()
                if inside_refs and ext in {".md", ".txt"}:
                    docs += 1
                if ext in SOURCE_EXT:
                    code += 1
    return assess(body, name=target.name, docs=docs, code=code,
                  rate=rate, factor=factor,
                  certainty="medium" if folder else "low-medium")


def as_text(d: dict[str, Any]) -> str:
    inst = d["install_points"]
    run = d["run_points"]
    rg = d["run_tokens"]
    a = d["assumptions"]
    cues = "、".join(d["cues"]) or "未识别"
    return "\n".join([
        f"### {d['name']} — {d['band']}",
        "",
        f"- 指令体积：约 {d['prompt_tokens']} tokens",
        "- 直接导入：仅本地复制，约 0 积分；其余费用另计",
        f"- AI 辅助安装：约 {inst['min']}–{inst['max']} 积分",
        f"- 常规单次开销：约 {run['min']}–{run['max']} 积分",
        f"- 运行令牌假设：约 {rg['min']}–{rg['max']}",
        f"- 置信度：{d['certainty']}",
        f"- 成本线索：{cues}",
        f"- 假设：每千令牌 {a['rate_per_1k']:g} 积分，模型倍率 ×{a['factor']:g}",
        "- 提醒：规划估算，实际以账单为准。",
    ])


def cli() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("target", help="skill folder or SKILL.md file")
    ap.add_argument("--rate", type=float, default=BASE_RATE)
    ap.add_argument("--factor", type=float, default=1.0)
    ap.add_argument("--out", choices=("json", "text"), default="json")
    return ap


def main() -> int:
    ap = cli()
    args = ap.parse_args()
    if not positive_floats(args.rate, args.factor):
        ap.error("rate and factor must be positive finite numbers")
    try:
        data = probe(args.target, args.rate, args.factor)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    print(as_text(data) if args.out == "text"
          else json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""源路径解析器 · 凤凰创壹内容工作台

把「知识库 / 语料库 / 云端节点」从写死路径改为可配置 + 自动探测。

解析优先级（每个源独立）：
  1. 环境变量  PHOENIX_KB_ROOT / PHOENIX_CORPUS_ROOT / PHOENIX_WORK_ROOT
  2. 配置文件  优先 ~/.workbuddy/config/phoenix-content-studio.sources.json
                其次 <skill>/config/sources.json
  3. 自动探测   按签名文件在候选根目录中打分匹配（目录改名/搬家后仍可命中）

用法：
  python resolve_sources.py                     # 人读状态
  python resolve_sources.py --json              # 机器读
  python resolve_sources.py --auto              # AI 自动配置（探测＋写配置，推荐首次使用）
  python resolve_sources.py --discover          # 只看探测候选
  python resolve_sources.py --init              # 手动配置（交互）
  python resolve_sources.py --set kb=D:\\path --set corpus=D:\\path --write
  python resolve_sources.py --doctor            # 逐文件体检
  python resolve_sources.py --where             # 显示配置文件位置

退出码：0=两库就绪；2=缺配置；3=配置存在但文件缺失
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from datetime import datetime
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SKILL_CONFIG = SKILL_DIR / "config" / "sources.json"
USER_CONFIG = Path.home() / ".workbuddy" / "config" / "phoenix-content-studio.sources.json"

# 知识库签名（相对 root）
KB_SIGNATURES = [
    ("凤凰创壹-业务知识库.md", 5),
    ("manifest.json", 3),
    ("_source/A-统一口径裁决表.md", 3),
    ("凤凰创壹口径校验规则.md", 2),
    ("INDEX.md", 2),
    ("_source", 2),
]
# 语料库签名
CORPUS_SIGNATURES = [
    ("售前方案语料库-新闻语料库.md", 5),
    ("语料台账.csv", 3),
    ("语料库使用指引.md", 2),
    ("统一检索库.md", 2),
    ("台账", 1),
]

PRUNE = {
    "node_modules", ".git", ".svn", "__pycache__", ".venv", "venv", "env",
    "_backup", "_history", "_archive", "_cache", "_work", "AppData", "Windows",
    "Program Files", "Program Files (x86)", "ProgramData", "$RecycleBin",
    "$Recycle.Bin", ".workbuddy", "System Volume Information", "dist", "build",
}


def _p(value: str | None) -> Path | None:
    if not value:
        return None
    try:
        return Path(os.path.expandvars(os.path.expanduser(str(value)))).resolve()
    except OSError:
        return Path(str(value))


def default_config() -> dict:
    return {
        "schema": 1,
        "updated_at": "",
        "work_root": "",
        "kb": {"root": "", "rules_file": "", "manifest": ""},
        "corpus": {"root": "", "main": "", "ledger": "", "guide": ""},
        "cloud": {
            "kb_node_id": "",
            "kb_space_id": "",
            "corpus_main_node": "",
            "corpus_guide_node": "",
            "corpus_ledger_node": "",
        },
        "search_roots": [],
        "notes": "本文件为机器相关配置，可在换机/迁移后重新运行 resolve_sources.py --init 重建。",
    }


def load_config() -> tuple[dict, Path | None]:
    """读配置：环境变量指定 > 用户级 > 技能目录。"""
    explicit = _p(os.environ.get("PHOENIX_CONFIG"))
    for path in [explicit, USER_CONFIG, SKILL_CONFIG]:
        if path and path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            cfg = default_config()
            _deep_update(cfg, data)
            return cfg, path
    return default_config(), None


def _deep_update(base: dict, extra: dict) -> dict:
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_update(base[k], v)
        else:
            base[k] = v
    return base


def candidate_roots(cfg: dict) -> list[Path]:
    roots: list[Path] = []
    env_work = _p(os.environ.get("PHOENIX_WORK_ROOT"))
    for item in [env_work, _p(cfg.get("work_root"))]:
        if item:
            roots.append(item)
    for item in cfg.get("search_roots") or []:
        p = _p(item)
        if p:
            roots.append(p)
    # 默认候选（只用于探测，不是硬依赖）
    home = Path.home()
    roots += [
        home / "WorkBuddy",
        home / "WorkBuddy" / "assets",
        Path("D:/WorkBuddy"),
        Path("D:/WorkBuddy/assets"),
        Path("D:/assets"),
        Path.cwd(),
        Path.cwd().parent,
    ]
    # 其他盘符的 WorkBuddy 目录（浅层探测）
    for drive in "CDEFG":
        for name in ("WorkBuddy", "WorkBuddy/assets"):
            roots.append(Path(f"{drive}:/{name}"))
    seen, out = set(), []
    for r in roots:
        key = str(r).lower()
        if key in seen:
            continue
        seen.add(key)
        if r.is_dir():
            out.append(r)
    return out


def score_dir(path: Path, signatures: list[tuple[str, int]]) -> int:
    score = 0
    for rel, weight in signatures:
        target = path / rel
        if target.exists():
            score += weight
    return score


def discover(kind: str, cfg: dict, max_depth: int = 4) -> list[dict]:
    """在候选根目录下按签名打分找两库，返回按分数降序的候选。"""
    signatures = KB_SIGNATURES if kind == "kb" else CORPUS_SIGNATURES
    results: list[dict] = []
    for root in candidate_roots(cfg):
        if score_dir(root, signatures) >= 5:
            results.append({"root": str(root), "score": score_dir(root, signatures), "depth": 0})
        for cur, dirs, _files in os.walk(root):
            cur_path = Path(cur)
            try:
                depth = len(cur_path.relative_to(root).parts)
            except ValueError:
                depth = 0
            if depth >= max_depth:
                dirs[:] = []
                continue
            dirs[:] = [d for d in dirs if d not in PRUNE and not d.startswith(".")]
            for d in dirs:
                child = cur_path / d
                s = score_dir(child, signatures)
                if s >= 5:
                    results.append({"root": str(child), "score": s, "depth": depth + 1})
    # 去重、按分数与浅层优先
    uniq: dict[str, dict] = {}
    for item in results:
        key = item["root"].lower()
        if key not in uniq or item["score"] > uniq[key]["score"]:
            uniq[key] = item
    return sorted(uniq.values(), key=lambda x: (-x["score"], x["depth"], x["root"]))


def resolve_one(kind: str, cfg: dict, discovered: list[dict] | None = None) -> dict:
    """按 环境变量 → 配置 → 自动探测 解析单个源。"""
    env_key = "PHOENIX_KB_ROOT" if kind == "kb" else "PHOENIX_CORPUS_ROOT"
    signatures = KB_SIGNATURES if kind == "kb" else CORPUS_SIGNATURES

    env_root = _p(os.environ.get(env_key))
    if env_root and env_root.is_dir():
        return {"root": str(env_root), "source": "env", "score": score_dir(env_root, signatures)}

    cfg_root = _p((cfg.get(kind) or {}).get("root"))
    if cfg_root and cfg_root.is_dir():
        return {"root": str(cfg_root), "source": "config", "score": score_dir(cfg_root, signatures)}

    if discovered is None:
        discovered = discover(kind, cfg)
    if discovered:
        best = discovered[0]
        return {"root": best["root"], "source": "auto", "score": best["score"]}

    return {"root": "", "source": "missing", "score": 0}


def kb_details(root: str, cfg: dict) -> dict:
    base = Path(root) if root else None
    detail: dict = {"root": root, "ok": False, "version": "", "module_count": None,
                    "rules_file": "", "missing": [], "warnings": []}
    if not base:
        detail["missing"].append("知识库根目录未解析")
        return detail
    manifest = base / "manifest.json"
    if not manifest.is_file():
        alt = _p((cfg.get("kb") or {}).get("manifest"))
        manifest = alt if alt and alt.is_file() else manifest
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            detail["version"] = str(data.get("version", ""))
            detail["module_count"] = data.get("module_count") or len(
                data.get("modules") or []) or None
            detail["manifest"] = str(manifest)
        except (json.JSONDecodeError, OSError) as exc:
            detail["warnings"].append(f"manifest.json 解析失败：{exc}")
    else:
        detail["missing"].append("manifest.json")
    rules = base / "凤凰创壹口径校验规则.md"
    if rules.is_file():
        detail["rules_file"] = str(rules)
    else:
        detail["missing"].append("凤凰创壹口径校验规则.md")
    for name in ("README.md", "INDEX.md", "_source"):
        if not (base / name).exists():
            detail["missing"].append(name)
    detail["ok"] = not detail["missing"]
    return detail


def corpus_details(root: str) -> dict:
    detail: dict = {"root": root, "ok": False, "main": "", "ledger": "",
                    "ingested": None, "excluded": None, "total": None,
                    "missing": [], "warnings": []}
    if not root:
        detail["missing"].append("语料库根目录未解析")
        return detail
    base = Path(root)
    main = base / "售前方案语料库-新闻语料库.md"
    if main.is_file():
        detail["main"] = str(main)
    else:
        detail["missing"].append("售前方案语料库-新闻语料库.md")
    ledger = base / "语料台账.csv"
    if ledger.is_file():
        detail["ledger"] = str(ledger)
        try:
            with ledger.open("r", encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.DictReader(fh))
            counts: dict[str, int] = {}
            for row in rows:
                status = (row.get("复核状态") or "").strip()
                counts[status] = counts.get(status, 0) + 1
            detail["total"] = len(rows)
            detail["ingested"] = counts.get("已入库", 0)
            detail["excluded"] = counts.get("已剔除", 0)
        except (OSError, csv.Error) as exc:
            detail["warnings"].append(f"台账读取失败：{exc}")
    else:
        detail["missing"].append("语料台账.csv")
    guide = base / "语料库使用指引.md"
    if guide.is_file():
        detail["guide"] = str(guide)
    detail["ok"] = not detail["missing"]
    return detail


def resolve_all(cfg: dict, use_discovery: bool = True) -> dict:
    disc_kb = discover("kb", cfg) if use_discovery else []
    disc_corpus = discover("corpus", cfg) if use_discovery else []
    kb = resolve_one("kb", cfg, disc_kb)
    corpus = resolve_one("corpus", cfg, disc_corpus)
    result = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "config_file": str(load_config()[1] or ""),
        "work_root": str(_p(cfg.get("work_root")) or ""),
        "kb": {**kb, **kb_details(kb["root"], cfg)},
        "corpus": {**corpus, **corpus_details(corpus["root"])},
        "cloud": cfg.get("cloud", {}),
        "ready": False,
    }
    result["ready"] = bool(result["kb"]["ok"] and result["corpus"]["ok"])
    return result


def print_status(data: dict) -> None:
    kb, corpus = data["kb"], data["corpus"]
    print("凤凰创壹内容工作台 · 源解析")
    print(f"配置文件：{data['config_file'] or '（未创建，使用自动探测）'}")
    print(f"工作根目录：{data['work_root'] or '（未设置）'}")
    print()
    print(f"[知识库] {'OK' if kb['ok'] else 'MISSING'}  来源={kb['source']}  评分={kb['score']}")
    print(f"  路径：{kb['root'] or '—'}")
    if kb.get("version"):
        print(f"  版本：{kb['version']}")
    if kb.get("module_count"):
        print(f"  模块数：{kb['module_count']}")
    if kb.get("missing"):
        print(f"  缺：{'、'.join(kb['missing'])}")
    print()
    print(f"[语料库] {'OK' if corpus['ok'] else 'MISSING'}  来源={corpus['source']}  评分={corpus['score']}")
    print(f"  路径：{corpus['root'] or '—'}")
    if corpus.get("ingested") is not None:
        print(f"  台账：{corpus['total']} 行 / 已入库 {corpus['ingested']} / 已剔除 {corpus['excluded']}")
    if corpus.get("missing"):
        print(f"  缺：{'、'.join(corpus['missing'])}")
    print()
    print(f"就绪：{'是' if data['ready'] else '否'}")
    if not data["ready"]:
        print("下一步：python scripts/resolve_sources.py --init")


def save_config(cfg: dict, target: Path | None = None) -> Path:
    target = target or _p(os.environ.get("PHOENIX_CONFIG")) or USER_CONFIG
    cfg["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def cmd_init(cfg: dict) -> int:
    print("首次配置：直接回车＝采用自动探测结果。\n")
    data = resolve_all(cfg)
    for kind, label in (("kb", "知识库"), ("corpus", "语料库")):
        cur = data[kind]["root"]
        tip = f"[{cur}]" if cur else "[未找到]"
        raw = input(f"{label}根目录 {tip}: ").strip().strip('"')
        cfg[kind]["root"] = raw or cur
    work = input(f"任务文件根目录 [{data['work_root'] or 'D:/WorkBuddy'}]: ").strip().strip('"')
    cfg["work_root"] = work or data["work_root"] or "D:/WorkBuddy"
    written = save_config(cfg)
    print(f"\n已写入：{written}")
    return 0 if resolve_all(cfg, use_discovery=False)["ready"] else 3


def cmd_auto(cfg: dict) -> int:
    """AI 自动配置：探测 → 写配置 → 回报。探测不到才需要用户给路径。"""
    kb_hits = discover("kb", cfg)
    corpus_hits = discover("corpus", cfg)
    if not kb_hits or not corpus_hits:
        missing = []
        if not kb_hits:
            missing.append("知识库")
        if not corpus_hits:
            missing.append("语料库")
        print(f"自动配置失败：未探测到{'、'.join(missing)}。", file=sys.stderr)
        print("请让用户告知目录，或运行 --init 手动指定。", file=sys.stderr)
        return 2
    cfg["kb"]["root"] = kb_hits[0]["root"]
    cfg["corpus"]["root"] = corpus_hits[0]["root"]
    if not cfg.get("work_root"):
        work = _p(os.environ.get("PHOENIX_WORK_ROOT")) or Path("D:/WorkBuddy")
        cfg["work_root"] = str(work if work.is_dir() else Path.home() / "WorkBuddy")
    if not cfg.get("search_roots"):
        cfg["search_roots"] = [str(Path(cfg["kb"]["root"]).parent),
                               str(Path(cfg["corpus"]["root"]).parent)]
    written = save_config(cfg)
    print(f"已自动配置并写入：{written}")
    print(f"  知识库 ← {cfg['kb']['root']}（评分 {kb_hits[0]['score']}）")
    print(f"  语料库 ← {cfg['corpus']['root']}（评分 {corpus_hits[0]['score']}）")
    return 0 if resolve_all(cfg, use_discovery=False)["ready"] else 3


def cmd_set(cfg: dict, pairs: list[str], write: bool) -> int:
    mapping = {
        "kb": ("kb", "root"), "corpus": ("corpus", "root"), "work": ("", "work_root"),
        "kb_node": ("cloud", "kb_node_id"), "kb_space": ("cloud", "kb_space_id"),
        "corpus_node": ("cloud", "corpus_main_node"),
    }
    for pair in pairs:
        if "=" not in pair:
            print(f"忽略无效参数：{pair}（应为 key=value）", file=sys.stderr)
            continue
        key, value = pair.split("=", 1)
        key = key.strip().lower()
        value = value.strip().strip('"')
        if key not in mapping:
            print(f"未知键：{key}（可用：{'、'.join(mapping)}）", file=sys.stderr)
            continue
        section, field = mapping[key]
        if section:
            cfg[section][field] = value
        else:
            cfg[field] = value
    if write:
        written = save_config(cfg)
        print(f"已写入：{written}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="解析知识库/语料库路径（配置 + 自动探测）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--discover", action="store_true", help="列出自动探测候选")
    parser.add_argument("--init", action="store_true", help="交互式首次配置")
    parser.add_argument("--auto", action="store_true",
                        help="AI 自动配置：探测两库并写配置（探测不到才退出 2）")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                        help="设置配置项：kb / corpus / work / kb_node / kb_space / corpus_node")
    parser.add_argument("--write", action="store_true", help="与 --set 配合，写入配置文件")
    parser.add_argument("--doctor", action="store_true", help="逐文件体检")
    parser.add_argument("--where", action="store_true", help="显示配置文件位置")
    parser.add_argument("--no-auto", action="store_true", help="禁用自动探测，只认配置")
    args = parser.parse_args()

    cfg, cfg_path = load_config()

    if args.where:
        print(f"用户级配置：{USER_CONFIG}  {'存在' if USER_CONFIG.is_file() else '不存在'}")
        print(f"技能级配置：{SKILL_CONFIG}  {'存在' if SKILL_CONFIG.is_file() else '不存在'}")
        print(f"当前生效：{cfg_path or '（无，使用自动探测）'}")
        return 0

    if args.auto:
        rc = cmd_auto(cfg)
        if args.json:
            print(json.dumps(resolve_all(cfg, use_discovery=False), ensure_ascii=False, indent=2))
        return rc

    if args.init:
        return cmd_init(cfg)

    if args.set:
        rc = cmd_set(cfg, args.set, args.write)
        if not args.write:
            data = resolve_all(cfg, use_discovery=not args.no_auto)
            (print(json.dumps(data, ensure_ascii=False, indent=2)) if args.json else print_status(data))
        return rc

    if args.discover:
        payload = {"kb": discover("kb", cfg), "corpus": discover("corpus", cfg)}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            for kind, label in (("kb", "知识库"), ("corpus", "语料库")):
                print(f"[{label}候选]")
                for item in payload[kind][:8]:
                    print(f"  {item['score']:>2}  {item['root']}")
                if not payload[kind]:
                    print("  （无命中）")
        return 0

    data = resolve_all(cfg, use_discovery=not args.no_auto)

    if args.doctor:
        ok = True
        for kind, label in (("kb", "知识库"), ("corpus", "语料库")):
            print(f"[{label}]")
            for key in ("main", "ledger", "guide", "rules_file", "manifest"):
                if key in data[kind]:
                    value = data[kind][key]
                    print(f"  {'OK ' if value else 'MISS'}  {key}: {value or '—'}")
            for miss in data[kind]["missing"]:
                ok = False
                print(f"  MISS  {miss}")
            for warn in data[kind]["warnings"]:
                print(f"  WARN  {warn}")
        return 0 if ok else 3

    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print_status(data)
    return 0 if data["ready"] else (3 if cfg_path else 2)


if __name__ == "__main__":
    sys.exit(main())

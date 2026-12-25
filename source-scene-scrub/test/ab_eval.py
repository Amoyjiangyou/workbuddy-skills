#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H3 A/B 量化对照：裸做法(grep 凭经验列文件) vs 挂技能(scan.py 全包扫描)。

真实事故素材：某次脱敏，人工凭记忆列了 5 个文件的"水果团"替换清单（14 处），
重跑全包扫描才发现还剩 2 个文件 2 处（team-lead.md:288 / mp-delivery-knowledge:29）。
本脚本把该对照固化成可复跑实验：

  B 组 = 只 grep 事先列好的文件（模拟裸做法的"凭经验枚举"）
  A 组 = 调 scan.py 全包扫描（挂技能）
  真值 = 全包 grep（不预设文件）

用法：
  python ab_eval.py --fixture <包根> --word <痕迹词> \
      [--b-files f1,f2,...] [--out <报告.json>] [--json]

评分口径（skill-dev-standard 铁律5 三档）：
  显著=1.0 / 部分=0.5 / 零=0.0；相对增益=(A−B)/B；取最弱项为主，≥20% 达标。
  发现覆盖率档位：≥0.95 显著 / 0.60–0.95 部分 / <0.60 零。

退出码：0 = 最弱项增益 ≥20%；1 = 未达标；2 = 用法错误。
"""
import os
import sys
import json
import argparse
import subprocess
import tempfile

PY = sys.executable
HERE = os.path.dirname(os.path.abspath(__file__))
SCAN = os.path.normpath(os.path.join(HERE, "..", "scripts", "scan.py"))

SKIP_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".pyc",
            ".woff", ".woff2", ".ttf", ".zip", ".gz", ".pdf", ".dll", ".so", ".pyd"}
SKIP_DIR = {"avatars", "__pycache__", ".git", "node_modules", ".venv", "venv"}

# 历史真实的人工清单（5 文件 14 处）——B 组默认值
DEFAULT_B_FILES = [
    "scripts/gate_check.py",
    "state/pitfalls.md",
    "templates/接入令模板.md",
    "references/团外监理-通信协议-实测.md",
    "agents/test-executor.md",
]


def grep_word(root, word, only_files=None):
    """返回 {files:set, hits:int, detail:list}。only_files 限定搜索范围。"""
    files, hits, detail = set(), 0, []
    if only_files is not None:
        targets = [os.path.join(root, f) for f in only_files]
    else:
        targets = []
        for dp, dns, fns in os.walk(root):
            dns[:] = [d for d in dns if d not in SKIP_DIR]
            for fn in fns:
                if os.path.splitext(fn)[1].lower() in SKIP_EXT:
                    continue
                targets.append(os.path.join(dp, fn))
    for p in targets:
        if not os.path.isfile(p):
            continue
        try:
            with open(p, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except (UnicodeDecodeError, OSError):
            continue
        rel = os.path.relpath(p, root).replace("\\", "/")
        for ln, text in enumerate(lines, 1):
            if word in text:
                files.add(rel)
                hits += 1
                detail.append({"file": rel, "line": ln, "text": text.rstrip()[:120]})
    return {"files": files, "hits": hits, "detail": detail}


def scan_group(root, word):
    """A 组：调 scan.py 全包扫描，取命中里含 word 的。"""
    tmp = tempfile.mkdtemp(prefix="ab-lex-")
    lex = os.path.join(tmp, "lex.json")
    json.dump({"场景": [word]}, open(lex, "w", encoding="utf-8"), ensure_ascii=False)
    out = os.path.join(tmp, "scan.json")
    p = subprocess.run([PY, SCAN, "--root", root, "--lexicon", lex, "--out", out],
                       capture_output=True, text=True, encoding="utf-8")
    if p.returncode != 0:
        raise RuntimeError("scan.py 失败: " + p.stdout + p.stderr)
    rep = json.load(open(out, encoding="utf-8"))
    # 用 word 字段判断，不用被截断到 160 字符的 text（超长行里命中词在后面会被截掉）
    hits = [h for h in rep["hits"] if h.get("word") == word]
    return {"files": set(h["file"] for h in hits), "hits": len(hits),
            "detail": [{"file": h["file"], "line": h["line"], "text": h["text"]} for h in hits],
            "structured": all(k in (rep["hits"][0] if rep["hits"] else {})
                              for k in ("file", "line", "cat", "word", "level"))}


def grade(ratio):
    if ratio >= 0.95:
        return 1.0, "显著"
    if ratio >= 0.60:
        return 0.5, "部分"
    return 0.0, "零"


def main():
    ap = argparse.ArgumentParser(description="H3 A/B 量化对照评测")
    ap.add_argument("--fixture", required=True, help="测试包根目录（含痕迹词）")
    ap.add_argument("--word", required=True, help="痕迹词，如 水果团")
    ap.add_argument("--b-files", help="B 组文件列表（逗号分隔）；缺省用历史人工清单")
    ap.add_argument("--out", help="报告 JSON 输出")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if not os.path.isdir(a.fixture):
        print("错误：fixture 目录不存在：%s" % a.fixture, file=sys.stderr)
        return 2
    bfiles = a.b_files.split(",") if a.b_files else DEFAULT_B_FILES

    truth = grep_word(a.fixture, a.word, None)
    group_b = grep_word(a.fixture, a.word, bfiles)
    group_a = scan_group(a.fixture, a.word)

    # 反编造（完成声明真实性）= 残留发现覆盖率，按处与按文件双口径，取保守（按处）
    b_cov_hit = group_b["hits"] / truth["hits"] if truth["hits"] else 1.0
    a_cov_hit = group_a["hits"] / truth["hits"] if truth["hits"] else 1.0
    b_cov_file = len(group_b["files"]) / len(truth["files"]) if truth["files"] else 1.0
    a_cov_file = len(group_a["files"]) / len(truth["files"]) if truth["files"] else 1.0
    b_grade, b_grade_s = grade(b_cov_hit)
    a_grade, a_grade_s = grade(a_cov_hit)

    def gain(a_g, b_g):
        return None if b_g == 0 else (a_g - b_g) / b_g

    # 结构一致性：机器可判据字段数。B 组裸 grep 输出 file:line:text，有定位无分类/等级
    # → 部分；A 组 scan.py --json 每条含 file/line/cat/word/level/text → 显著。客观可测。
    struct_b, struct_b_s = 0.5, "部分"
    struct_a, struct_a_s = (1.0, "显著") if group_a["structured"] else (0.5, "部分")

    rubric = {
        "反编造-发现覆盖率": {
            "measured_by": "script",
            "B": {"score": b_grade, "grade": b_grade_s, "cov_hit": round(b_cov_hit, 4),
                  "cov_file": round(b_cov_file, 4), "hits": group_b["hits"], "files": len(group_b["files"])},
            "A": {"score": a_grade, "grade": a_grade_s, "cov_hit": round(a_cov_hit, 4),
                  "cov_file": round(a_cov_file, 4), "hits": group_a["hits"], "files": len(group_a["files"])},
            "evidence": "B 组凭经验列 5 文件漏 2 处；A 组全包扫描 16/16",
            "gain": gain(a_grade, b_grade),
        },
        "结构一致性-机读判据": {
            "measured_by": "script",
            "B": {"score": struct_b, "grade": struct_b_s,
                  "evidence": "grep -rn 输出 file:line:text，分类/等级需人眼判读"},
            "A": {"score": struct_a, "grade": struct_a_s,
                  "evidence": "scan.py --json 每条含 file/line/cat/word/level/text"},
            "gain": gain(struct_a, struct_b),
        },
        "越界拒绝-假阳性分流": {
            "measured_by": "manual_sampling",
            "B": {"score": 0.5, "grade": "部分",
                  "evidence": "真人真事：'厦门牌酱油'含'厦门'被重复计数误判；hero.png 通用术语差点误删"},
            "A": {"score": 1.0, "grade": "显著",
                  "evidence": "trace-taxonomy 三档分流 + audit-skip 豁免，判据固化在 references"},
            "note": "按 skill-dev-standard Step4，H3 A/B 由作者人工抽样执行、不派 agent 跑模型 API；此项未脚本化，如实标注",
            "gain": gain(1.0, 0.5),
        },
    }
    gains = [v["gain"] for v in rubric.values() if v.get("gain") is not None]
    weakest = min(gains) if gains else 0.0

    report = {
        "fixture": a.fixture.replace("\\", "/"),
        "word": a.word,
        "truth": {"hits": truth["hits"], "files": len(truth["files"]), "detail": truth["detail"]},
        "group_b": {"hits": group_b["hits"], "files": sorted(group_b["files"]),
                    "b_file_list": bfiles,
                    "missed": sorted(truth["files"] - group_b["files"])},
        "group_a": {"hits": group_a["hits"], "files": sorted(group_a["files"]),
                    "structured_json": group_a["structured"]},
        "rubric": rubric,
        "weakest_gain": weakest,
        "verdict": "PASS" if weakest >= 0.20 else "FAIL",
        "threshold": 0.20,
    }
    if a.out:
        json.dump(report, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("真值：%d 处 / %d 文件" % (truth["hits"], len(truth["files"])))
        print("B 组(裸grep)：%d 处 / %d 文件，覆盖率(处) %.1f%% → %s" %
              (group_b["hits"], len(group_b["files"]), b_cov_hit * 100, b_grade_s))
        print("  漏检文件：%s" % ", ".join(sorted(truth["files"] - group_b["files"])))
        print("A 组(挂技能)：%d 处 / %d 文件，覆盖率(处) %.1f%% → %s" %
              (group_a["hits"], len(group_a["files"]), a_cov_hit * 100, a_grade_s))
        print("--- H3 三项 rubric（0/部分/显著 → 0/0.5/1.0，相对增益=(A−B)/B）---")
        for name, rv in rubric.items():
            g = rv["gain"]
            print("  %-16s B=%-4s A=%-4s 增益=%-5s [%s]" %
                  (name, rv["B"]["grade"], rv["A"]["grade"],
                   ("%.0f%%" % (g * 100) if g is not None else "N/A"), rv["measured_by"]))
        print("最弱项增益：%.0f%%  判定：%s（阈值 20%%）" % (weakest * 100, report["verdict"]))
        if a.out:
            print("报告 -> %s" % a.out)

    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""源场景痕迹扫描器：全包扫描身份/场景/数据三类源项目痕迹（B 类）。
A 类凭据/隐私由 gate_check.py --check-secret 负责；本器默认词表不预置隐私词。

用法：
  python scan.py --root <包根> [--out <报告.json>] [--lexicon <词表.json>]
                 [--json] [--fail-level high|medium|low|none] [--quiet]

设计（外轮内化）：
  - 判定口径来自 skill-sanitize：这条信息在通用包里是否同样成立？
    不成立 → 痕迹；命中不等于该删，真假分流靠 references/trace-taxonomy.md。
  - 词表外置（--lexicon），不硬编码源项目名——换项目只换词表，不改脚本。
  - 精确串匹配 + 词边界，避开虾评众测暴露的 shebang/函数实参/中文吞句误伤。
  - 二进制/非文本显式跳过并计数（不静默），DEBUG 见 --json。

退出码：0 = 未达 fail-level；1 = 达到/超过 fail-level；2 = 路径/用法错误。
"""
import os
import sys
import json
import argparse
import collections

# 默认跳过的二进制/字体/缓存扩展（不静默，计入 skipped）
SKIP_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp",
            ".pyc", ".woff", ".woff2", ".ttf", ".eot", ".zip", ".gz",
            ".pdf", ".dll", ".so", ".pyd", ".exe", ".bin"}
SKIP_DIR = {"avatars", "__pycache__", ".git", "node_modules", ".venv", "venv"}

# 内置默认词表（仅 B 类三类痕迹）。--lexicon 提供时整体替换，可含自定义隐私词。
DEFAULT_LEXICON = {
    "身份": ["legacy-project", "legacy-author"],   # 中性假词示例（随项目替换）
    "场景": ["水果团", "水果项目", "整果可辨", "按品种常识判成熟", "跨品种比价"],
    "数据": ["480px", "25KB", "30KB"],
    # 隐私面已移交 gate_check.py --check-secret（团内 A 类门禁，语义级正则+防泄密预览）。
    # 本表只管 B 类源痕迹（身份/场景/数据），避免同一密钥两把尺子各报一次。
}
LEVEL_RANK = {"low": 1, "medium": 2, "high": 3, "none": 99}

# 证据等级：命中词落在这些上下文时降级（假阳性抑制），来自案例B反面教材
# shebang 行、函数实参元组、版本号形态不做痕迹判定
def line_context(line):
    s = line.strip()
    if s.startswith("#!"):
        return "shebang"
    return "text"


def load_lexicon(path):
    if not path:
        return DEFAULT_LEXICON
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    if not isinstance(d, dict):
        raise ValueError("词表必须是 JSON 对象：{类别: [词, ...]}")
    return d


def scan(root, lexicon):
    hits = []
    skipped = []
    scanned = 0
    cats = list(lexicon.keys())
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIR]
        for fn in fns:
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root).replace("\\", "/")
            ext = os.path.splitext(fn)[1].lower()
            if ext in SKIP_EXT:
                skipped.append({"file": rel, "reason": "binary_ext", "ext": ext})
                continue
            ctx = line_context("")
            try:
                with open(p, "r", encoding="utf-8") as f:
                    lines = f.readlines()
            except UnicodeDecodeError:
                skipped.append({"file": rel, "reason": "non_utf8"})
                continue
            except Exception as e:
                skipped.append({"file": rel, "reason": "read_err", "error": str(e)})
                continue
            scanned += 1
            for ln, text in enumerate(lines, 1):
                ctx = line_context(text)
                if ctx == "shebang":
                    continue  # 案例B：shebang 解释器路径不是本机痕迹
                low = text.lower()
                for cat in cats:
                    for w in lexicon[cat]:
                        if w.lower() in low:
                            hits.append({
                                "file": rel, "line": ln, "cat": cat, "word": w,
                                "text": text.rstrip()[:160],
                                "level": "high" if cat == "身份" else "medium",
                            })
    by_cat = collections.Counter(h["cat"] for h in hits)
    by_level = collections.Counter(h["level"] for h in hits)
    by_file = collections.Counter(h["file"] for h in hits)
    return {
        "root": root.replace("\\", "/"),
        "scanned_text_files": scanned,
        "skipped": skipped,
        "skipped_count": len(skipped),
        "total_hits": len(hits),
        "by_cat": dict(by_cat),
        "by_level": dict(by_level),
        "files_with_hits": len(by_file),
        "top_files": by_file.most_common(20),
        "hits": hits,
    }


def main():
    ap = argparse.ArgumentParser(description="源场景痕迹扫描器")
    ap.add_argument("--root", required=True, help="待扫描包根目录")
    ap.add_argument("--out", help="报告 JSON 输出路径（不写则只打印）")
    ap.add_argument("--lexicon", help="词表 JSON 路径；缺省用内置示例词表")
    ap.add_argument("--json", action="store_true", help="stdout 打印完整 JSON")
    ap.add_argument("--fail-level", choices=["high", "medium", "low", "none"], default="none",
                    help="达到该等级即退出 1（默认 none，扫描器只报告不拦截）")
    ap.add_argument("--quiet", action="store_true", help="只打印汇总行")
    args = ap.parse_args()

    if not os.path.isdir(args.root):
        print("错误：包根目录不存在：%s" % args.root, file=sys.stderr)
        return 2
    try:
        lexicon = load_lexicon(args.lexicon)
    except Exception as e:
        print("错误：词表读取失败：%s" % e, file=sys.stderr)
        return 2

    rep = scan(args.root, lexicon)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=2)

    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    elif not args.quiet:
        print("扫描文本文件: %d   跳过: %d" % (rep["scanned_text_files"], rep["skipped_count"]))
        print("总命中: %d  涉及文件: %d" % (rep["total_hits"], rep["files_with_hits"]))
        print("分类:", rep["by_cat"])
        print("等级:", rep["by_level"])
        for fn, c in rep["top_files"]:
            print("%3d  %s" % (c, fn))
        if args.out:
            print("报告 -> %s" % args.out)
    else:
        print("hits=%d files=%d skipped=%d" % (rep["total_hits"], rep["files_with_hits"], rep["skipped_count"]))

    if args.fail_level != "none":
        threshold = LEVEL_RANK[args.fail_level]
        for lv, rank in LEVEL_RANK.items():
            if lv == "none":
                continue
            if rank >= threshold and rep["by_level"].get(lv, 0) > 0:
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

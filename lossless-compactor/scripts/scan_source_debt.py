#!/usr/bin/env python3
"""源债扫描器：只改产物不改生成器，下次重跑就把压缩打回原形——
这个"源债"目前靠手记，本脚本把它落成机器检查。

用法:
    python scan_source_debt.py <目录或文件...> [--ledger LEDGER.json] [--json]
    python scan_source_debt.py ./src --ledger source_debt.json

扫描对象: build*.{js,py}、*build*.py、*gen*.{js,py} 等生成器嫌疑文件，
         或显式传入的任意文件。

判定规则（一种坏法一条规则）:
    [py] json.dumps 带 indent 且无紧凑 separators  → 源债（重跑输出缩进件）
    [py] json.dumps 无 separators                  → 源债（默认带 ", " ": " 空白）
    [py] json.dumps 带 separators=(',', ':')       → 干净
    [js] JSON.stringify(x, null, 2)                → 源债（缩进输出）
    [js] JSON.stringify(x)                         → 干净（stringify 默认紧凑）
    [?]  生成器嫌疑文件里没有找到任何数据写出调用   → 存疑（需人工确认，不算债）

退出码: 0 = 无源债；1 = 发现源债；2 = 用法/读取错误。
--ledger: 把本次结果并入台账 JSON（含时间戳与技能版本），重复文件覆盖旧状态。
"""
import sys
import os
import re
import json
import glob
import argparse

SKILL_VERSION = "2.3.0"

GEN_PATTERNS = ("build*.js", "build*.py", "*build*.py", "*gen*.js", "*gen*.py", "*generate*.py")

DUMPS_RE = re.compile(r"json\.dumps\s*\(")
STRINGIFY_RE = re.compile(r"JSON\.stringify\s*\(")
# separators=(',', ':') 或 separators=(",", ":")：两元素字符串元组即视为紧凑
COMPACT_SEP_RE = re.compile(
    r"separators\s*=\s*\(\s*['\"][^'\"]*['\"]\s*,\s*['\"][^'\"]*['\"]\s*\)")
INDENT_RE = re.compile(r"\bindent\s*=")


def find_generators(paths):
    """把输入路径展开成生成器文件清单。目录按嫌疑模式 glob，文件直取。"""
    files = []
    for p in paths:
        if os.path.isfile(p):
            files.append(p)
        elif os.path.isdir(p):
            for pat in GEN_PATTERNS:
                files.extend(glob.glob(os.path.join(p, "**", pat), recursive=True))
        else:
            raise FileNotFoundError(p)
    seen = set()
    out = []
    for f in sorted(files):
        rl = os.path.realpath(f)
        if rl not in seen:
            seen.add(rl)
            out.append(f)
    return out


def audit_py(text):
    """py 生成器：逐个 json.dumps 调用判干净/源债。返回 (status, reasons)。"""
    reasons = []
    n_dumps = len(DUMPS_RE.findall(text))
    if n_dumps == 0:
        return "unknown", ["未发现 json.dumps 调用，需人工确认写出方式"]
    has_compact = bool(COMPACT_SEP_RE.search(text))
    has_indent = bool(INDENT_RE.search(text))
    if has_compact and not has_indent:
        return "clean", ["%d 处 json.dumps 均带紧凑 separators" % n_dumps]
    if has_indent:
        reasons.append("json.dumps 带 indent 且无紧凑 separators，重跑会输出缩进件")
    if not has_compact:
        reasons.append("json.dumps 缺 separators=(',', ':')，重跑会输出默认空白")
    return "debt", reasons


def audit_js(text):
    """js 生成器：JSON.stringify 判干净/源债。返回 (status, reasons)。"""
    calls = STRINGIFY_RE.findall(text)
    if not calls:
        return "unknown", ["未发现 JSON.stringify 调用，需人工确认写出方式"]
    if re.search(r"JSON\.stringify\s*\([^)]*,\s*(null|undefined)\s*,", text):
        return "debt", ["JSON.stringify(x, null, 2) 会输出缩进件，重跑打回压缩原形"]
    return "clean", ["%d 处 JSON.stringify 默认紧凑" % len(calls)]


def audit_file(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        return "error", ["读取失败: %s" % e]
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        return audit_py(text)
    if ext == ".js":
        return audit_js(text)
    return "unknown", ["非 .py/.js 生成器，需人工确认"]


def main():
    ap = argparse.ArgumentParser(
        prog="scan_source_debt.py",
        description="源债扫描器：生成器还会不会把压缩打回原形，扫出来落台账。")
    ap.add_argument("paths", nargs="+", help="目录或生成器文件")
    ap.add_argument("--ledger", help="源债台账 JSON 路径（并入写入）")
    ap.add_argument("--json", action="store_true", help="机器可读输出")
    args = ap.parse_args()

    try:
        files = find_generators(args.paths)
    except FileNotFoundError as e:
        print("路径不存在: %s" % e)
        sys.exit(2)
    if not files:
        print("未扫到任何生成器嫌疑文件（build*/*gen*.py/js）——目录不对或模式未命中。")
        sys.exit(2)

    import time
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    results = []
    debt_count = 0
    for f in files:
        status, reasons = audit_file(f)
        if status == "debt":
            debt_count += 1
        results.append({"file": os.path.abspath(f), "status": status,
                        "reasons": reasons, "checked_at": now, "skill_version": SKILL_VERSION})

    if args.json:
        print(json.dumps({"debt": debt_count, "results": results},
                         ensure_ascii=False, indent=2))
    else:
        for r in results:
            mark = {"clean": "干净", "debt": "源债", "unknown": "存疑",
                    "error": "读不了"}[r["status"]]
            print("[%s] %s" % (mark, r["file"]))
            for why in r["reasons"]:
                print("    - %s" % why)
        print("== 生成器 %d 件：干净 %d / 源债 %d / 存疑+读不了 %d =="
              % (len(results),
                 sum(1 for r in results if r["status"] == "clean"),
                 debt_count,
                 sum(1 for r in results if r["status"] not in ("clean", "debt"))))

    if args.ledger:
        ledger = []
        if os.path.isfile(args.ledger):
            try:
                with open(args.ledger, "r", encoding="utf-8") as f:
                    ledger = json.load(f)
            except (json.JSONDecodeError, OSError):
                print("告警: 台账 %s 读不了，按空台账重建" % args.ledger)
        by_file = {e.get("file"): e for e in ledger if isinstance(e, dict)}
        for r in results:
            by_file[r["file"]] = r
        merged = sorted(by_file.values(), key=lambda e: e.get("file", ""))
        with open(args.ledger, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=2)
        if not args.json:
            print("台账已更新: %s（%d 条）" % (args.ledger, len(merged)))

    sys.exit(1 if debt_count else 0)


if __name__ == "__main__":
    main()

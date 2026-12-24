#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_batch.py —— 批量回归编排器：一次跑完目录下所有 spec，逐套汇总。

用途：升级包 / 专家包 / 码道包把多个技能挂在一起交付时，每个技能各有一份回归
spec，人工逐个跑会漏。本编排器只做一件事：发现 spec → 逐套调用 run_regression.py
→ 汇总 PASS/FAIL/SKIP。判定逻辑零复制，全部复用执行器，避免两套口径漂移。

用法:
    python scripts/run_batch.py <spec目录> [--json report.json] [--fail-fast]

发现规则：目录下（含一层子目录）所有 .json 且顶层含非空 cases 数组即视为 spec；
不符合的 json 静默跳过（如机读报告文件），不误报。

退出码: 0 = 全部 spec 全过；1 = 任一 spec 有 FAIL；2 = 用法/目录错误。
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

BATCH_VERSION = "1.0.0"
RUNNER = Path(__file__).resolve().parent / "run_regression.py"


def discover(spec_dir):
    """发现 spec 文件：顶层含非空 cases 数组的 JSON。返回按名排序的路径列表。"""
    found = []
    for p in sorted(Path(spec_dir).rglob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if isinstance(data, dict) and isinstance(data.get("cases"), list) and data["cases"]:
            found.append(p)
    return found


def main():
    ap = argparse.ArgumentParser(description="批量回归编排器（升级包/码道包挂载件一次跑完）")
    ap.add_argument("spec_dir", help="spec 目录（递归发现含 cases 的 JSON）")
    ap.add_argument("--json", dest="json_out", default="", help="机读汇总报告输出路径")
    ap.add_argument("--fail-fast", action="store_true", help="首个 FAIL 即停，后续 spec 标 NOT-RUN")
    args = ap.parse_args()

    d = Path(args.spec_dir)
    if not d.is_dir():
        print("SPEC-ERROR  spec 目录不存在: %s" % d)
        return 2
    specs = discover(d)
    if not specs:
        print("SPEC-ERROR  目录内未发现任何 spec（含非空 cases 数组的 JSON）: %s" % d)
        return 2

    rows = []
    total = {"pass": 0, "fail": 0, "skip": 0, "specs": 0, "spec_fail": 0}
    stopped = False
    for sp in specs:
        if stopped:
            rows.append({"spec": sp.name, "status": "NOT-RUN", "detail": "前序 FAIL，--fail-fast 中止"})
            print("%-6s %-40s  %s" % ("NOT-RUN", sp.name, "前序 FAIL，--fail-fast 中止"))
            continue
        p = subprocess.run([sys.executable, str(RUNNER), "--spec", str(sp)],
                           capture_output=True, text=True, errors="replace")
        out = (p.stdout or "") + (p.stderr or "")
        summary = None
        if p.returncode == 2:
            status = "ERROR"
            rows.append({"spec": sp.name, "status": status, "detail": out.strip()[:300]})
            total["spec_fail"] += 1
            if args.fail_fast:
                stopped = True
            continue
        for line in out.splitlines():
            if line.startswith("== ") and "汇总:" in line:
                frag = line.split("汇总:", 1)[1]
                summary = {}
                for part in frag.replace("==", "").split():
                    if "=" in part:
                        k, v = part.split("=", 1)
                        try:
                            summary[k.strip()] = int(v.strip())
                        except ValueError:
                            pass
        if p.returncode == 1 or (summary and summary.get("FAIL", 0)):
            status = "FAIL"
            total["spec_fail"] += 1
        else:
            status = "PASS"
        total["pass"] += summary.get("PASS", 0) if summary else 0
        total["fail"] += summary.get("FAIL", 0) if summary else 0
        total["skip"] += summary.get("SKIP", 0) if summary else 0
        total["specs"] += 1
        rows.append({"spec": sp.name, "status": status,
                     "detail": (out.strip().splitlines()[-2:] if out.strip() else [])})
        print("%-6s %-40s  %s" % (status, sp.name, (summary or {})))
        if status == "FAIL" and args.fail_fast:
            stopped = True

    print()
    print("== 批量回归 v%s 汇总: spec=%d PASS=%d FAIL=%d SKIP=%d 失败spec=%d ==" % (
        BATCH_VERSION, total["specs"], total["pass"], total["fail"], total["skip"], total["spec_fail"]))
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps({"batch_version": BATCH_VERSION, "specs": rows, "total": total},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        print("机读报告: %s" % args.json_out)
    return 1 if total["spec_fail"] else 0


if __name__ == "__main__":
    sys.exit(main())

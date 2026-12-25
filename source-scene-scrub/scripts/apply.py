#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""脱敏替换执行器：读替换清单，每处带命中数断言，全部校验通过才落盘。

用法：
  python apply.py --root <包根> --plan <清单.json> [--dry-run] [--no-backup]
                  [--anchor <anchors.md> --anchor-key <锚行标识>]
                  [--report <落盘.json>]

清单格式（JSON）：
{
  "替换": [
    {"file": "agents/x.md", "pairs": [
       {"old": "水果团", "new": "来源项目", "expect": 3},
       {"old": "默认 480", "new": "默认 800", "expect": 1}
    ]}
  ],
  "md5锚": [{"file": "scripts/compress_photo.py", "anchor": "state/anchors.md",
            "line_contains": "compress_photo.py", "note": "团内脱敏版"}]
}

防坑（内化虾评众测反面教材）：
  - 先全量校验所有 expect，任一不符 → 退出 1，一个文件都不写（杜绝部分成功）
  - 落盘前备份整包到包外 --backup 目录（默认 <root>.bak-<时间戳>）
  - 精确串替换，不碰 shebang / 函数实参 / 中文句子（正则方案会改坏代码）
  - md5 锚重算后写回锚行，保证跨机一致性检测不误报

退出码：0 = 全部替换成功；1 = 命中数失配（未写盘）；2 = 路径/用法错误。
"""
import os
import sys
import json
import time
import shutil
import hashlib
import argparse


def load_plan(path):
    with open(path, "r", encoding="utf-8") as f:
        plan = json.load(f)
    if "替换" not in plan or not isinstance(plan["替换"], list):
        raise ValueError("清单必须含 '替换' 数组")
    return plan


def validate(root, plan):
    """先全量校验，返回 (errors, resolved)。resolved 含每个文件的最终文本。"""
    errors = []
    resolved = []
    for item in plan["替换"]:
        rel = item["file"]
        p = os.path.join(root, rel)
        if not os.path.isfile(p):
            errors.append("%s: 文件不存在" % rel)
            continue
        with open(p, "r", encoding="utf-8") as f:
            txt = f.read()
        orig = txt
        for pair in item["pairs"]:
            old, new, expect = pair["old"], pair["new"], pair["expect"]
            actual = txt.count(old)
            if actual != expect:
                errors.append("%s: 期望 %d 命中, 实际 %d [%s]" % (rel, expect, actual, old[:40]))
            txt = txt.replace(old, new)
        resolved.append((rel, orig, txt))
    return errors, resolved


def backup(root, backup_dir):
    if os.path.exists(backup_dir):
        print("警告：备份目录已存在，跳过备份：%s" % backup_dir, file=sys.stderr)
        return False
    shutil.copytree(root, backup_dir)
    return True


def recompute_anchors(root, plan):
    notes = []
    for a in plan.get("md5锚", []):
        target = os.path.join(root, a["file"])
        anchor = os.path.join(root, a["anchor"])
        if not os.path.isfile(target) or not os.path.isfile(anchor):
            notes.append("锚文件缺失，跳过：%s" % a["file"])
            continue
        md5 = hashlib.md5(open(target, "rb").read()).hexdigest()
        with open(anchor, "r", encoding="utf-8") as f:
            lines = f.readlines()
        hit = 0
        for i, line in enumerate(lines):
            if a["line_contains"] in line and "|" in line:
                cols = line.rstrip("\n").split("|")
                # 锚行形如 | 名 | md5 xxx · note | 源 | 日期 |
                for j, c in enumerate(cols):
                    if "md5" in c.lower():
                        cols[j] = " md5 %s · %s " % (md5, a.get("note", "团内脱敏版"))
                        break
                lines[i] = "|".join(cols) + ("\n" if line.endswith("\n") else "")
                hit += 1
        if hit != 1:
            notes.append("锚行命中 %d (期望1)，跳过：%s" % (hit, a["anchor"]))
            continue
        with open(anchor, "w", encoding="utf-8", newline="") as f:
            f.writelines(lines)
        notes.append("OK %s md5=%s" % (a["file"], md5[:12]))
    return notes


def main():
    ap = argparse.ArgumentParser(description="脱敏替换执行器")
    ap.add_argument("--root", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--dry-run", action="store_true", help="只校验不写盘")
    ap.add_argument("--no-backup", action="store_true")
    ap.add_argument("--backup", help="备份目录（默认 <root>.bak-<时间戳>）")
    ap.add_argument("--anchor", help="兼容旧调用：锚文件（建议在清单里写 md5锚）")
    ap.add_argument("--anchor-key", help="兼容旧调用：锚行标识")
    ap.add_argument("--report", help="落盘执行报告 JSON")
    args = ap.parse_args()

    if not os.path.isdir(args.root) or not os.path.isfile(args.plan):
        print("错误：root 目录或 plan 文件不存在", file=sys.stderr)
        return 2
    try:
        plan = load_plan(args.plan)
    except Exception as e:
        print("错误：清单读取失败：%s" % e, file=sys.stderr)
        return 2

    # 兼容旧的单锚调用
    if args.anchor and args.anchor_key and not plan.get("md5锚"):
        # 无目标脚本可算 md5，提示改用清单格式
        print("提示：--anchor/--anchor-key 旧式调用不支持 md5 重算，请在清单里写 'md5锚' 段",
              file=sys.stderr)

    errors, resolved = validate(args.root, plan)
    if errors:
        print("!!! 命中数失配，未写盘（0 个文件被修改）:")
        for e in errors:
            print("  " + e)
        return 1

    total = sum(len(item["pairs"]) for item in plan["替换"])
    print("校验通过：%d 文件 / %d 处替换" % (len(resolved), total))

    report = {"dry_run": args.dry_run, "files": len(resolved), "pairs": total,
              "backup": None, "writes": [], "anchors": []}
    if args.dry_run:
        print("[dry-run] 未写盘")
        if args.report:
            json.dump(report, open(args.report, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        return 0

    if not args.no_backup:
        bd = args.backup or ("%s.bak-%s" % (args.root.rstrip("/\\"), time.strftime("%Y%m%d-%H%M%S")))
        backup(args.root, bd)
        report["backup"] = bd
        print("备份 -> %s" % bd)

    for rel, orig, txt in resolved:
        with open(os.path.join(args.root, rel), "w", encoding="utf-8", newline="") as f:
            f.write(txt)
        report["writes"].append(rel)
        print("OK  %s" % rel)

    report["anchors"] = recompute_anchors(args.root, plan)
    for n in report["anchors"]:
        print(n)

    if args.report:
        json.dump(report, open(args.report, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("=== 全部替换完成 ===")
    return 0


if __name__ == "__main__":
    sys.exit(main())

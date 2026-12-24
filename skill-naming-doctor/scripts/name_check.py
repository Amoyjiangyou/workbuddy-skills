#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""name_check.py —— 技能/专家命名确定性校验（纯标准库，零第三方依赖）。

定位：**起名阶段**的候选校验（打包前、闸门体检前），与提交闸门（audit.py）互补
不重复——闸门管"包"，本脚本管"名"。判据同源引用：平台实测 G14/G15、全库实证
表（见 references/naming-rules.md 每条判据的来源标注），本脚本不发明新判据。

用法：
  python name_check.py --name my-skill --display-zh "我的技能" \
      --display-en "My Skill" [--paid] [--family "a-x,b-x"] [--file "xx..md"] \
      [--dir-name my-skill] [--desc "简介"] [--json out]
  §7.6 新增：保留词排除 / 目录名=name / description 非空无 XML。

退出码：0 = 无 FAIL（WARN 允许）；1 = 存在 FAIL；2 = 用法错（一项输入都没给）。
输出：逐条 FAIL/WARN/PASS 行 + 汇总；--json 出机读报告。
"""
import argparse
import json
import re
import sys
from pathlib import Path

NAME_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
ZH_PAID_ALLOWED = re.compile(r"^[\u4e00-\u9fffA-Za-z0-9\-—]+$")
# Windows/DOS 设备保留名：无号四件 + 带号两族
_RESERVED_BASE = ("CON", "PRN", "AUX", "NUL")
_RESERVED_NUMBERED = ("COM", "LPT")
RESERVED = set(_RESERVED_BASE) | {
    prefix + str(k) for prefix in _RESERVED_NUMBERED for k in range(1, 10)}
ILLEGAL = set(':*?"<>|\\')


def run_checks(args):
    """职责：执行全部判据。返回：(行列表, fail 数, warn 数)。行 = (级别, id, 文案)。"""
    rows = []

    def add(level, cid, msg):
        rows.append((level, cid, msg))

    # ---- 1. name 字段格式（全库实证 27/27 英文小写+连字符） ----
    name = args.name or ""
    if name:
        if not NAME_RE.match(name):
            add("FAIL", "NAME-FORMAT",
                "name 只允许英文小写+数字+连字符、字母开头、不以连字符结尾（实得 %r）" % name)
        elif len(name) > 64:
            add("FAIL", "NAME-LENGTH", "name 超长（%d > 64）" % len(name))
        else:
            add("PASS", "NAME-FORMAT", "格式合法")
    # ---- 2. displayName.zh 长度（平台实测 G14：付费资产 >15 字被驳，英文逐字母计 1） ----
    zh = args.display_zh or ""
    if zh:
        if len(zh) > 15:
            add("FAIL" if args.paid else "WARN", "ZH-LENGTH",
                "display_name.zh %d 字%s（平台对付费资产实测 >15 字驳回）"
                % (len(zh), "，付费资产为硬红线" if args.paid else "，非付费仅提示"))
        else:
            add("PASS", "ZH-LENGTH", "%d 字" % len(zh))
        # ---- 3. displayName.zh 字符集（平台实测 G15：付费资产仅中英文数字-—） ----
        if args.paid and not ZH_PAID_ALLOWED.match(zh):
            add("FAIL", "ZH-CHARSET",
                "付费资产名称含空格或特殊字符（实证：1 个空格即被拦）")
        elif not args.paid and zh != zh.strip():
            add("WARN", "ZH-CHARSET", "首尾空白建议去掉")
        else:
            add("PASS", "ZH-CHARSET", "字符合法")
    # ---- 4. display_name_en 长度（全库实证 ≤60 字符） ----
    en = args.display_en or ""
    if en:
        if len(en) > 60:
            add("FAIL", "EN-LENGTH", "display_name_en %d 字符 > 60" % len(en))
        else:
            add("PASS", "EN-LENGTH", "%d 字符" % len(en))
        if any(ord(c) > 127 for c in en):
            add("WARN", "EN-CHARSET", "英文名含非 ASCII 字符，建议纯 ASCII")
    # ---- 5. 系列化命名（内部约定：同族共享前缀，防检索分散） ----
    if args.family:
        fam = [x.strip() for x in args.family.split(",") if x.strip()]
        if len(fam) >= 2:
            if len(set(fam)) != len(fam):
                add("FAIL", "FAMILY-DUP", "族内重名: %s" % sorted(set(
                    x for x in fam if fam.count(x) > 1)))
            else:
                prefixes = set()
                for x in fam:
                    prefixes.add(x.split("-")[0])
                if len(prefixes) > 1 and args.name and args.name in fam:
                    add("WARN", "FAMILY-PREFIX",
                        "族内前缀不一（%s），系列化命名建议统一前缀" % sorted(prefixes))
                else:
                    add("PASS", "FAMILY-PREFIX", "前缀一致或本名不在族内")
    # ---- 6. 文件名安全（平台实测 F12：连续点/尾点尾空格/非法字符/保留名 → 解析失败） ----
    # 注意：必须用原始字符串判定。Windows 的 pathlib/os 层会把尾点尾空格静默剥掉，
    # 而平台开包拿到的是原始名——本判据的价值正是抓"本地看不出来"的坑。
    if args.file:
        n = args.file.replace("\\", "/").rsplit("/", 1)[-1]
        stem = n.split(".", 1)[0]
        problems = []
        if ".." in n:
            problems.append("含连续点")
        if n != n.rstrip("."):
            problems.append("以点结尾")
        if n != n.strip():
            problems.append("以空格结尾或含首尾空白")
        if any(c in ILLEGAL for c in n):
            problems.append("含非法字符 :*?\"<>|\\")
        if stem.upper() in RESERVED:
            problems.append("系统保留名 %s" % stem.upper())
        if problems:
            add("FAIL", "FILE-SAFETY", "%s: %s" % (n, "；".join(problems)))
        else:
            add("PASS", "FILE-SAFETY", "安全")
    # ---- 7. 保留词排除（报告 §7.6：name 禁 anthropic/claude 及组合）----
    if name:
        RESERVED_WORDS = ("anthropic", "claude")
        hit = [w for w in RESERVED_WORDS if w in name.lower()]
        if hit:
            add("FAIL", "NAME-RESERVED",
                "name 含平台保留词 %s（报告 §7.6 硬约束，跨平台可移植性差）" % ", ".join(hit))
        else:
            add("PASS", "NAME-RESERVED", "无保留词")
    # ---- 8. 目录名与 name 一致（报告 §7.6/§11：目录 kebab-case 且与 name 完全一致）----
    if args.dir_name and name:
        if args.dir_name != name:
            add("FAIL", "DIR-MISMATCH",
                "目录名 %r ≠ name %r（报告 §7.6：目录名必须与 name 完全一致）"
                % (args.dir_name, name))
        else:
            add("PASS", "DIR-MISMATCH", "目录名与 name 一致")
    # ---- 9. description 非空 + XML 标签（报告 §7.6：非空且无 XML 尖括号标签）----
    if args.desc is not None:
        if not args.desc.strip():
            add("FAIL", "DESC-EMPTY", "description 为空（报告 §7.6：必填非空）")
        else:
            tags = re.findall(r"<[A-Za-z][^>]*>", args.desc)
            if tags:
                add("FAIL", "DESC-XML", "description 含 XML 标签 %s（报告 §7.6 禁 XML 标签）" % tags[:3])
            else:
                add("PASS", "DESC-EMPTY", "description 非空、无 XML 标签")
    if not rows:
        return rows, 0, 0
    nfail = sum(1 for lv, _, _ in rows if lv == "FAIL")
    nwarn = sum(1 for lv, _, _ in rows if lv == "WARN")
    return rows, nfail, nwarn


def main():
    ap = argparse.ArgumentParser(description="技能/专家命名确定性校验（起名阶段）")
    ap.add_argument("--name", default="", help="候选 name（英文小写+连字符）")
    ap.add_argument("--display-zh", default="", help="候选中文展示名")
    ap.add_argument("--display-en", default="", help="候选英文展示名")
    ap.add_argument("--paid", action="store_true", help="按付费资产口径硬判（G14/G15）")
    ap.add_argument("--family", default="", help="逗号分隔的同族名单（系列化校验）")
    ap.add_argument("--file", default="", help="附带校验一个候选文件名安全性")
    ap.add_argument("--dir-name", default="", help="候选目录名（校验与 name 完全一致，报告 §7.6）")
    ap.add_argument("--desc", default=None, help="候选 description（校验非空/无XML标签，报告 §7.6）")
    ap.add_argument("--json", dest="json_out", default="", help="机读报告输出路径")
    args = ap.parse_args()

    if not (args.name or args.display_zh or args.display_en or args.file or args.family
            or args.dir_name or (args.desc is not None)):
        print("USAGE-ERROR  至少给 --name / --display-zh / --display-en / --family / --file / --dir-name / --desc 其一")
        return 2

    rows, nfail, nwarn = run_checks(args)
    for lv, cid, msg in rows:
        print("%-4s %-12s %s" % (lv, cid, msg))
    npass = sum(1 for lv, _, _ in rows if lv == "PASS")
    print()
    print("== 汇总: PASS=%d WARN=%d FAIL=%d ==" % (npass, nwarn, nfail))
    if args.json_out:
        Path(args.json_out).write_text(json.dumps({
            "checks": [{"level": lv, "id": cid, "msg": msg} for lv, cid, msg in rows],
            "summary": {"pass": npass, "warn": nwarn, "fail": nfail},
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print("机读报告: %s" % args.json_out)
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())

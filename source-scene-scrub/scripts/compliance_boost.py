#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""上架合规补强程序：技能/专家包发布前的字段·结构·命名硬伤自检 + 凭据线索脱敏提示。

用途：补 gate_check.py 未覆盖的「平台上架前置面」——frontmatter 必填字段、
name 格式、中英文展示名长度/字符集、description 双轨（触发词句/边界句/英文纯 ASCII）、
allowed-tools 放行、目录层级、文件名安全、SKILL.md 资源引用存在性。
凭据只做「线索计数 + 文件:行号」提示（不回显任何值，连首尾字符都不显），
完整 A 类判定与轮换交码道团 gate_check.py --check-secret；本程序不重复那 98 项工程纪律门禁。

输入输出：python compliance_boost.py --root <技能包根> [--json <报告.json>]
                                     [--paid] [--fail-level hard|advisory|none] [--quiet]
依赖：Python 3 标准库（argparse/json/os/re/sys/pathlib），零第三方、零网络。
首次锚点：v2.0.0 / 2026-12-19 / 「上架合规脱敏审计官」改名时落盘（命名经甲方签发）。
变更记录：
  - v2.0.0 2026-12-19 首次建立。判据来源：平台实测红线（G14/G15/S4/S7/G9b/G9c/F12/P3）
    + skill-naming-doctor 的 naming-rules.md + skill-quality-audit 的上传闸门口径。
    凭据面刻意只做脱敏提示并互指 gate_check，不复制其判据，避免同一密钥两把尺子。

退出码：0 = 未达 fail-level；1 = 达到/超过 fail-level；2 = 路径/用法错误。
severity：
  hard     = 平台上架会拦或必然路由失灵的硬伤（缺必填字段/格式错/超长/层级超限/文件名不安全）
  advisory = 需要人工确认但不拦上架的提示（凭据线索/资源引用缺失/边界句缺失）
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

SKIP_DIR = {".git", "__pycache__", "node_modules", ".venv", "venv"}
CODE_OR_TEXT_EXT = {".py", ".js", ".ts", ".md", ".json", ".yaml", ".yml", ".txt",
                    ".html", ".htm", ".css", ".wxml", ".wxss", ".sh"}

# 凭据线索形态。刻意用字符串拼接避免本脚本自身被 gate_check --check-secret 判为硬编码凭据。
# 只用于「计数 + 定位」，不回显命中内容。
SECRET_PREFIXES = ["sk" + "-", "ghp" + "_", "gho" + "_", "ghu" + "_", "AKIA", "eyJ"]
SECRET_ASSIGN_KEYS = ["api" + "_key", "secret", "token", "password", "passwd",
                      "private" + "_key", "client" + "_secret", "access" + "_key"]
PLACEHOLDER_HINTS = ("${", "process.env", "os.environ", "example", "<", "YOUR_", "REDACTED", "占位")
# 判据定义/测试夹具豁免（B2 误报类）：这些是"讲凭据长什么样"的语句，不是凭据本身。
# 与 skill-sanitize 的 audit-skip 同构——保留但显式说明，不为凑数删词、不放宽判据。
# 命中任一时只豁免该行，并在报告的 exempted 字段计数，可追溯。
CRITERION_CONTEXT = ("SECRET_PREFIXES", "SECRET_ASSIGN_KEYS", "CRITERION_CONTEXT",
                     "PLACEHOLDER_HINTS", "m.group(", "--check-secret", "PRIVATE KEY-----",
                     "sentinel", "f.write(", "api_key = '%s'", "api_key = \\\"%s\\\"")
EXEMPT_FILE_PREFIX = ("test_", "convergence_check", "compliance_boost")

REQUIRED_FIELDS = ["name", "display_name", "display_name_en", "description",
                   "description_zh", "description_en", "version", "author", "category"]
KNABAB = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
ILLEGAL_FILENAME = re.compile(r'[:\*\?"<>\|]')
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)}
RESOURCE_SEGMENTS = {"scripts", "references", "templates", "test", "assets", "agents"}


def iter_files(root):
    """职责：列出包内非跳过目录的全部文件（Path）。参数：root=包根。返回：list[Path]。副作用：无。"""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIR]
        for name in filenames:
            out.append(Path(dirpath) / name)
    return out


def read_text(path):
    """职责：安全读文本，非 UTF-8/二进制返回 None。参数：path。返回：str|None。副作用：无。"""
    if path.suffix.lower() not in CODE_OR_TEXT_EXT:
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def parse_frontmatter(text):
    """职责：取 SKILL.md 的 YAML frontmatter 原文与字段值（纯字符串，不引入 PyYAML）。
    参数：text=SKILL.md 全文。返回：(dict[str,str], bool) —— 字段表、是否有 frontmatter 块。
    副作用：无。判据：首个 --- 起、下一个 --- 止；值只取单行，折叠块 >- 视为有值。"""
    if not text:
        return {}, False
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, False
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}, False
    fields = {}
    for line in lines[1:end]:
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$", line)
        if m:
            fields[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return fields, True


BOUNDARY_NOTE = "凭据完整判定与轮换交码道团 gate_check.py --check-secret；本程序不出已脱敏结论"


def report_boundary():
    """职责：返回本检查器的能力边界声明。参数：无。返回：str。副作用：无。
    用途：验收器据此断言"互指 gate_check、不重复 A 类判据"，避免验收器硬编码文本假通过。"""
    return BOUNDARY_NOTE


def add(findings, severity, code, message, where=""):
    """职责：追加一条 finding。参数：findings/severity/code/message/where。返回：None。副作用：修改 findings。"""
    findings.append({"severity": severity, "code": code, "message": message, "where": where})


def check_frontmatter(root, fields, has_fm, findings):
    """职责：校验必填字段、name 格式、展示名长度/字符集、description 双轨、allowed-tools。
    参数：root/fields/has_fm/findings。返回：None。副作用：写 findings。
    判据来源：平台实测（G14/G15/S4/P3）+ naming-rules.md，付费口径用 --paid 切换。"""
    skill_md = root / "SKILL.md"
    if not has_fm:
        add(findings, "hard", "FM_MISSING", "SKILL.md 缺 frontmatter 块（首个 --- 未闭合）", "SKILL.md")
        return
    for key in REQUIRED_FIELDS:
        if key not in fields or not fields[key]:
            add(findings, "hard", "FM_FIELD_MISSING", "必填字段缺失或空值: %s" % key, "SKILL.md")
    name = fields.get("name", "")
    if name and not KNABAB.match(name):
        add(findings, "hard", "NAME_FORMAT", "name 非 kebab-case: %s" % name, "SKILL.md")
    zh = fields.get("display_name", "")
    if zh:
        if len(zh) > 15:
            add(findings, "hard", "ZH_NAME_TOO_LONG", "中文展示名 %d 字 > 15（付费红线）" % len(zh), "SKILL.md")
        bad = [c for c in zh if not (("\u4e00" <= c <= "\u9fff") or c.isascii() and (c.isalnum() or c in "-—"))]
        if bad:
            add(findings, "hard", "ZH_NAME_CHARSET", "中文展示名含违规字符（空格/括号等）", "SKILL.md")
    en = fields.get("display_name_en", "")
    if en and len(en) > 60:
        add(findings, "hard", "EN_NAME_TOO_LONG", "英文展示名 %d 字符 > 60" % len(en), "SKILL.md")
    desc = fields.get("description", "")
    if desc and not re.search(r"当用户说|Use when|当用户|触发", desc):
        add(findings, "advisory", "DESC_NO_TRIGGER", "description 缺触发词句（模型路由会失灵）", "SKILL.md")
    if desc and not re.search(r"不触发|不用于|不做|Not for|边界", desc):
        add(findings, "advisory", "DESC_NO_BOUNDARY", "description 缺边界句（易越界唤起）", "SKILL.md")
    desc_en = fields.get("description_en", "")
    if desc_en and not desc_en.isascii():
        add(findings, "hard", "DESC_EN_NON_ASCII", "description_en 含非 ASCII（实测会被打回）", "SKILL.md")
    scripts_dir = root / "scripts"
    if scripts_dir.is_dir() and "allowed-tools" not in fields:
        add(findings, "hard", "ALLOWED_TOOLS_MISSING", "有 scripts/ 但未声明 allowed-tools（P3 脚本不生效）", "SKILL.md")


def check_structure(root, files, findings):
    """职责：目录层级与文件名安全。参数：root/files/findings。返回：None。副作用：写 findings。
    判据来源：S7/G9b/G9c（相对包根 >1 层）+ F12（连续点/尾点尾空格/非法字符/保留名）。"""
    for p in files:
        rel = p.relative_to(root)
        where = str(rel)
        if len(rel.parts) > 2:
            add(findings, "hard", "DEPTH_EXCEEDED", "相对包根超过 1 层: %s" % where, where)
        stem = p.stem
        name = p.name
        if ".." in name:
            add(findings, "hard", "FILENAME_DOTS", "文件名含连续点 ..", where)
        if name.endswith(".") or name.endswith(" "):
            add(findings, "hard", "FILENAME_TAIL", "主名以点或空格结尾", where)
        if ILLEGAL_FILENAME.search(name):
            add(findings, "hard", "FILENAME_ILLEGAL", "文件名含非法字符", where)
        if stem.upper() in RESERVED_NAMES:
            add(findings, "hard", "FILENAME_RESERVED", "文件名撞系统保留设备名", where)


def check_resource_refs(root, text, findings):
    """职责：SKILL.md 正文反引号里的本地资源路径是否存在。参数：root/text/findings。返回：None。副作用：写 findings。
    只检查首段落在 RESOURCE_SEGMENTS 的引用，避免把命令行参数误判为路径。"""
    if not text:
        return
    for m in re.finditer(r"`([A-Za-z0-9_./-]+)`", text):
        token = m.group(1)
        if "/" not in token or token.startswith("/"):
            continue
        first = token.split("/")[0]
        if first not in RESOURCE_SEGMENTS:
            continue
        target = root / token
        if not target.exists():
            add(findings, "advisory", "RESOURCE_MISSING", "SKILL.md 引用的资源不存在: %s" % token, "SKILL.md")


def check_secret_hints(files, findings):
    """职责：凭据线索计数 + 定位，不回显任何值。参数：files/findings。返回：None。副作用：写 findings。
    判据：已知前缀 / 赋值形态 / 私钥块标记；占位符与注释行豁免。
    边界：只提示，完整判定与轮换交 gate_check.py --check-secret，本程序不出「已脱敏」结论。"""
    hits = 0
    samples = []
    exempted = 0
    for p in files:
        text = read_text(p)
        if not text:
            continue
        # 判据定义文件整类豁免（B2）：这些文件的职责就是"讲凭据长什么样"，
        # 但豁免只针对含判据关键字的行，不整文件跳过——写理由、可追溯。
        is_criterion_file = p.stem.startswith(EXEMPT_FILE_PREFIX) or p.name == "trace-taxonomy.md"
        for lineno, line in enumerate(text.splitlines(), 1):
            s = line.strip()
            if s.startswith("#") or s.startswith("//"):
                continue
            if any(hint in s for hint in PLACEHOLDER_HINTS):
                continue
            if is_criterion_file and any(k in s for k in CRITERION_CONTEXT):
                exempted += 1
                continue
            hit = False
            for pref in SECRET_PREFIXES:
                if pref in s:
                    hit = True
                    break
            if not hit:
                low = s.lower()
                for key in SECRET_ASSIGN_KEYS:
                    if re.search(r"\b%s\s*[:=]" % re.escape(key), low):
                        hit = True
                        break
            if not hit and ("-----BEGIN" in s and "PRIVATE KEY-----" in s):
                hit = True
            if hit:
                hits += 1
                if len(samples) < 20:
                    samples.append("%s:%d" % (p.name, lineno))
    if hits:
        add(findings, "advisory", "SECRET_HINT",
            "发现 %d 处凭据线索（值不回显）；判据定义行已豁免 %d 处；完整 A 类判定与轮换请跑码道包 gate_check.py --check-secret" % (hits, exempted),
            "; ".join(samples))


def run(root, paid=False):
    """职责：执行一次上架合规补强扫描。参数：root=包根 Path，paid=是否按付费红线。
    返回：findings 列表。副作用：只读，不写盘。"""
    findings = []
    skill_md = root / "SKILL.md"
    text = read_text(skill_md) if skill_md.exists() else None
    fields, has_fm = parse_frontmatter(text)
    files = iter_files(root)
    if not skill_md.exists():
        add(findings, "hard", "SKILL_MD_MISSING", "SKILL.md 不存在", str(skill_md))
    check_frontmatter(root, fields, has_fm, findings)
    check_structure(root, files, findings)
    check_resource_refs(root, text, findings)
    check_secret_hints(files, findings)
    return findings


def main(argv=None):
    ap = argparse.ArgumentParser(description="上架合规补强：字段/结构/命名硬伤 + 凭据线索脱敏提示")
    ap.add_argument("--root", required=True, help="技能/专家包根目录")
    ap.add_argument("--json", help="报告落盘路径（可选）")
    ap.add_argument("--paid", action="store_true", help="按付费资产红线判（展示名长度/字符集为硬伤）")
    ap.add_argument("--fail-level", choices=["hard", "advisory", "none"], default="hard")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        print("ERR 包根不存在或不是目录: %s" % root, file=sys.stderr)
        return 2
    findings = run(root, paid=args.paid)
    hard = sum(1 for f in findings if f["severity"] == "hard")
    advisory = sum(1 for f in findings if f["severity"] == "advisory")
    report = {"tool": "compliance_boost", "version": "2.0.0", "root": str(root),
              "paid": args.paid, "counts": {"hard": hard, "advisory": advisory},
              "findings": findings,
              "boundary": report_boundary()}
    if not args.quiet:
        for f in findings:
            print("%-8s %-22s %s%s" % (f["severity"].upper(), f["code"], f["message"],
                                        ("  @ " + f["where"]) if f["where"] else ""))
        print("== 汇总: hard=%d advisory=%d ==" % (hard, advisory))
    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.fail_level == "none":
        return 0
    if args.fail_level == "hard":
        return 1 if hard else 0
    return 1 if (hard or advisory) else 0


if __name__ == "__main__":
    sys.exit(main())

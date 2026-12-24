#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill-naming-doctor 简介检查器与查重器自测（零第三方依赖）。
覆盖 desc_check.py 与 dup_check.py 的正负向用例。
退出码：0 = 全过；1 = 有 FAIL。"""
import subprocess, sys, tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
PY = sys.executable
PASS_N = FAIL_N = 0
def check(tid, cond, detail=""):
    global PASS_N, FAIL_N
    if cond:
        PASS_N += 1
        print("PASS  %s" % tid)
    else:
        FAIL_N += 1
        print("FAIL  %s  %s" % (tid, detail))

def run(args):
    p = subprocess.run([PY] + [str(a) for a in args], capture_output=True, text=True, timeout=60)
    return p.returncode, (p.stdout or "") + (p.stderr or "")

GOOD = ('"生成确定性回归报告：纯标准库运行器跑完全部正负向用例，先建沙箱再逐条校验退出码。'
        '当用户说「跑回归」「写用例库」「上线前回归」「固化测试」「CI 接回归」时使用。'
        '不替代人工验收，不构成质量保证承诺。"')

try:
    # ---- desc_check ----
    c, o = run([SCRIPTS / "desc_check.py", "--text", GOOD])
    check("D1 好简介通过", c == 0 and "FAIL=0" in o, o[:200])
    c, o = run([SCRIPTS / "desc_check.py", "--text", '"设计完整的课堂教学教案。"'])
    check("D2 薄简介 FAIL", c == 1 and "DESC-LEN" in o and "DESC-TRIGGER" in o, o[:200])
    c, o = run([SCRIPTS / "desc_check.py", "--text",
                '"帮你把数据弄成干净的表格哦，帮你省时间，帮你搞定一切，先看看再处理，'
                '当用户说「处理数据」时使用。"'])
    check("D3 白话过密 WARN", c == 0 and "DESC-BALANCE" in o and "白话过密" in o, o[:250])
    c, o = run([SCRIPTS / "desc_check.py", "--text",
                '"确定性引擎校验工作流矩阵口径：审计回归基线台账。当用户说「跑」时使用。不触发。"'])
    check("D4 术语过密 WARN", c == 0 and "术语过密" in o, o[:250])
    c, o = run([SCRIPTS / "desc_check.py", "--text",
                '"生成报告：一键搞定。当用户说「做报告」时使用。"'])
    check("D5 一目了然 PASS", "DESC-GLANCE" in o, o[:250])
    c, o = run([SCRIPTS / "desc_check.py", "--text",
                '"最强工具，完美无敌，帮你搞定报告台账。当用户说「做」时使用，先跑后报，确定性校验。"'])
    check("D6 吹嘘词 WARN", c == 0 and "DESC-HYPE" in o and "吹嘘" in o, o[:250])
    c, o = run([SCRIPTS / "desc_check.py", "--text",
                '生成报告：当用户说「做报告」时使用，先跑后报，台账输出，帮你省事，不触发。'])
    check("D7 冒号未引号 FAIL", c == 1 and "DESC-YAML" in o, o[:200])
    c, o = run([SCRIPTS / "desc_check.py", "--file",
                HERE.parent / "SKILL.md"])
    check("D8 自包 frontmatter 通过", c == 0, o[:200])
    c, o = run([SCRIPTS / "desc_check.py"])
    check("D9 无参退出 2", c == 2, "rc=%d" % c)
    # ---- §7.5/§7.6/§8.6 新增判据（含负向注入）----
    import tempfile as _tf
    _tmp = Path(_tf.mkdtemp(prefix="nmd_field_"))
    # 折叠块简介
    p1 = _tmp / "folded.md"
    p1.write_text('---\nname: x\ndescription: >\n  生成确定性审计报告，先扫描后校验，逐条对账输出清单。'
                  '当用户说「审计」「跑校验」时使用。不触发人工验收，不替代质检闸门。\n---\n正文', encoding="utf-8")
    c, o = run([SCRIPTS / "desc_check.py", "--file", p1])
    check("D17 折叠块 WARN", c == 0 and "DESC-FOLDED" in o, o[:200])
    # 非标准字段
    p2 = _tmp / "nonstd.md"
    p2.write_text('---\nname: x\ndescription: "生成确定性审计报告，先扫描后校验，逐条对账输出清单。'
                  '当用户说「审计」「跑校验」时使用。不触发人工验收，不替代质检闸门。"\n'
                  'Output: 报告\n---\n正文', encoding="utf-8")
    c, o = run([SCRIPTS / "desc_check.py", "--file", p2])
    check("D18 非标准字段 WARN", c == 0 and "FIELD-NONSTD" in o, o[:200])
    # XML 标签
    p3 = _tmp / "xml.md"
    p3.write_text('---\nname: x\ndescription: "生成<b>报告</b>。当用户说「审计」时使用。不触发人工验收。"\n---\n正文',
                  encoding="utf-8")
    c, o = run([SCRIPTS / "desc_check.py", "--file", p3])
    check("D19 XML 标签 FAIL", c == 1 and "DESC-XML" in o, o[:200])
    # 超 1024
    p4 = _tmp / "long.md"
    longdesc = "生成确定性审计报告。" + "校验" * 600
    p4.write_text('---\nname: x\ndescription: "%s"\n---\n正文' % longdesc, encoding="utf-8")
    c, o = run([SCRIPTS / "desc_check.py", "--file", p4])
    check("D20 超1024 FAIL", c == 1 and "DESC-1024" in o, o[:200])
    # ---- dup_check ----
    c, o = run([SCRIPTS / "dup_check.py", "--name", "regression-harness",
                "--display-zh", "一键回归 Harness"])
    check("D10 精确撞名 FAIL", c == 1 and "DUP-NAME" in o, o[:250])
    c, o = run([SCRIPTS / "dup_check.py", "--name", "totally-fresh-skill",
                "--display-zh", "量子井盖排列审计官"])
    check("D11 全新名通过", c == 0 and "FAIL=0" in o, o[:250])
    c, o = run([SCRIPTS / "dup_check.py", "--name", "totally-fresh-skill",
                "--display-zh", "技能命名医生"])
    check("D12 展示名撞名 FAIL", c == 1 and "DUP-DN" in o, o[:250])
    c, o = run([SCRIPTS / "dup_check.py", "--name", "skill-quality-audit-x",
                "--display-zh", "独角兽比较学顾问"])
    check("D13 同前缀 WARN 放行", c == 0 and "DUP-PREFIX" in o, o[:250])
    c, o = run([SCRIPTS / "dup_check.py", "--name", "fresh-thing",
                "--display-zh", "回归报告生成器", "--display-en", "Regression Report Generator"])
    check("D14 英文名查重可用", "DUP-EN" in o and c == 0, o[:250])
    c, o = run([SCRIPTS / "dup_check.py", "--name", "fresh-thing",
                "--display-zh", "独角兽比较学顾问"])
    check("D15 缺英文名 WARN", "未提供 --display-en" in o and c == 0, o[:250])
    c, o = run([SCRIPTS / "dup_check.py", "--name", "a", "--display-zh", "无",
                "--corpus", "/nonexistent/corpus.json"])
    check("D16 语料缺失退出 2", c == 2, "rc=%d" % c)
finally:
    pass
print("== 汇总: PASS=%d FAIL=%d ==" % (PASS_N, FAIL_N))
sys.exit(1 if FAIL_N else 0)

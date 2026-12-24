#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""简介确定性检查器（desc_check.py）
职责：对技能/专家的 description 草稿或 SKILL.md frontmatter 逐条判 PASS/FAIL/WARN。
判据来源：市场语料句式统计（references/naming-corpus.json，64 样本；55 采集 2026-12-16 + 9 GitHub 高分 2026-12-20）
+ 平台 YAML 冒号实证（skill-quality-audit S4 同源）
+ 报告 §7.5/§7.6/§8.6（1024 硬上限 / XML 标签 / 折叠块 / 非标准字段）。
退出码：0 = 无 FAIL（WARN 允许）/ 1 = 有 FAIL / 2 = 用法错。
"""
import argparse, re, sys, io

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

RESULTS = []
def add(level, code, msg):
    RESULTS.append((level, code, msg))

TRIGGER_RE = re.compile(r"(当用户说|触发词|触发关键词|时使用|时启用|Trigger when|Use when)")
BOUNDARY_RE = re.compile(r"(不触发|不适用|不构成|不替代|不编造|不出具|不适用于|Skip if)")
MECHANISM_RE = re.compile(r"(先|支持|内置|自动|确定性|逐步|一键|退出码|实跑|校验)")

# ---- 双轨平衡判据（用户签发 2026-12-16：术语/白话比例平衡；术语给 GEO/AI 看，
#      白话给人看；功能一目了然；术语用词高端大气）----
DELIVERABLE_RE = re.compile(
    r"(报告|图标|清单|脚本|表格|教案|台账|日志|徽章|标志|页面|配置|研报|档案|"
    r"SVG|PNG|Excel|PPT|PDF|JSON|HTML|样板|模板|方案|证据|规格书|命名|简介|说明书|文档)")
TERM_RE = re.compile(
    r"(确定性|引擎|审计|校验|工作流|闭环|诊断|守卫|对账|口径|矢量|规格|矩阵|"
    r"检索友好|系列化|指纹|回归|拦截|调度|基线|护栏|完备|体系)")
PLAIN_RE = re.compile(
    r"(怎么|一句话|帮你|省|别|糊|白干|踩坑|搞定|卡顿|变慢|满了|怕|上手|直接|"
    r"先…后|好不好|会不会|能不能)")
HYPE_RE = re.compile(r"(非常|超级|最强|第一|顶级|绝了|无敌|震撼|完美|极致神器)")

def check_description(text, pre_quoted=False):
    """职责：对单条 description 文本判级。pre_quoted=True 表示值在源文件里已整体加引号。
    返回：None。副作用：写 RESULTS。"""
    L = len(text)
    if L < 40:
        add("FAIL", "DESC-LEN", "长度 %d 字 <40：语料显示薄简介（如 12 字）在检索与唤起两端都吃亏" % L)
    elif L > 600:
        add("WARN", "DESC-LEN", "长度 %d 字 >600：平台展示可能截断，建议压缩" % L)
    else:
        add("PASS", "DESC-LEN", "长度 %d 字，在语料均值 263 字附近" % L)
    if TRIGGER_RE.search(text):
        add("PASS", "DESC-TRIGGER", "含触发词句（语料覆盖 47%）")
    else:
        add("FAIL", "DESC-TRIGGER", "缺触发词句（当用户说…/触发词：…/Use when）——AI 唤起靠它")
    if BOUNDARY_RE.search(text):
        add("PASS", "DESC-BOUNDARY", "含边界句（不触发/不适用/不构成…）")
    else:
        add("WARN", "DESC-BOUNDARY", "缺边界句：语料仅 13% 有边界句，但防误唤起靠它，建议补")
    if MECHANISM_RE.search(text):
        add("PASS", "DESC-MECH", "含机制词（先…/支持/内置/确定性…）")
    else:
        add("WARN", "DESC-MECH", "缺机制词：语料 58% 用机制词做差异化，纯能力罗列易同质")
    # YAML 冒号安全（S4 同源）：值含冒号必须整体双引号
    self_quoted = text.startswith('"') and text.endswith('"')
    if not pre_quoted and not self_quoted and (":" in text or "：" in text):
        add("FAIL", "DESC-YAML", "值含冒号但未用双引号整体包裹——平台 Go-YAML 会报 mapping values 错")
    # ---- 双轨平衡（用户签发判据）----
    head = text[:40]
    if DELIVERABLE_RE.search(head):
        add("PASS", "DESC-GLANCE", "功能一目了然：前 40 字即出现成品名词（%s）"
            % DELIVERABLE_RE.search(head).group(1))
    else:
        add("FAIL", "DESC-GLANCE", "功能不一目了然：前 40 字没有产出物名词（报告/图标/表格/SVG…）——"
            "白话轨要求读者第一眼看到'能得到什么'")
    n_term = len(TERM_RE.findall(text))
    n_plain = len(PLAIN_RE.findall(text))
    if n_term and n_plain:
        add("PASS", "DESC-BALANCE", "双轨平衡：术语轨 %d 处（给 GEO/AI）+ 白话轨 %d 处（给人）" % (n_term, n_plain))
    elif n_term and not n_plain:
        add("WARN", "DESC-BALANCE", "术语过密（%d 处术语、0 处白话）——给人看的白话轨缺失，"
            "非专业读者读不懂功能" % n_term)
    elif n_plain and not n_term:
        add("WARN", "DESC-BALANCE", "白话过密（%d 处白话、0 处术语）——给 GEO/AI 的术语轨缺失，"
            "专业检索与唤起吃亏" % n_plain)
    else:
        add("WARN", "DESC-BALANCE", "双轨均缺：既无高位术语也无白话表述")
    if HYPE_RE.search(text):
        add("WARN", "DESC-HYPE", "含营销吹嘘词（%s）——高端大气=克制精准的专业术语，不是夸张形容词"
            % HYPE_RE.search(text).group(1))
    else:
        add("PASS", "DESC-HYPE", "无吹嘘词，术语口径克制专业")

# §7.6 报告硬约束：description ≤1024、无 XML 标签；折叠块需运行时支持
NONSTANDARD_FIELDS = ("Output", "Perguntar", "Input", "Triggers")
XML_TAG_RE = re.compile(r"<[A-Za-z][^>]*>")


def check_frontmatter(path):
    """职责：解析 SKILL.md frontmatter 并检查 description 与双语字段。返回：None。"""
    t = io.open(path, encoding="utf-8").read()
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", t, re.S)
    if not m:
        add("FAIL", "FM-PARSE", "frontmatter 不闭合")
        return
    fm = m.group(1)
    # §8.6 折叠块简介：description: > 依赖解析器正确处理多行，落盘前须在运行时验证
    folded = re.search(r"^description:\s*[>|][-+]?\s*$", fm, re.M)
    if folded:
        add("WARN", "DESC-FOLDED", "description 用折叠块（>）：依赖解析器正确处理多行，"
            "须在目标运行时验证展开结果（报告 §8.6）")
    def get(k):
        mm = re.search(r"^%s:\s*(.+?)\s*$" % k, fm, re.M)
        return mm.group(1).strip().strip('"') if mm else None
    d = get("description")
    raw = re.search(r"^description:\s*(.+?)\s*$", fm, re.M)
    quoted = bool(raw and raw.group(1).strip().startswith('"') and raw.group(1).strip().endswith('"'))
    if folded:
        # 折叠块：取后续缩进行拼成全文
        block = re.search(r"^description:\s*[>|][-+]?\s*\n((?:[ \t]+.+\n?)+)", fm, re.M)
        d = " ".join(line.strip() for line in block.group(1).splitlines()) if block else ""
    if not d:
        add("FAIL", "DESC-MISS", "description 缺失")
    else:
        check_description(d, pre_quoted=quoted or bool(folded))
        # §7.6 硬长度 1024（check_description 的 600 是展示截断 WARN，此处是平台硬上限）
        if len(d) > 1024:
            add("FAIL", "DESC-1024", "description %d 字符 > 1024（报告 §7.6 硬约束）" % len(d))
        else:
            add("PASS", "DESC-1024", "%d 字符 ≤ 1024" % len(d))
        tags = XML_TAG_RE.findall(d)
        if tags:
            add("FAIL", "DESC-XML", "description 含 XML 标签 %s（报告 §7.6 禁 XML 标签）" % tags[:3])
        else:
            add("PASS", "DESC-XML", "无 XML 标签")
    for k in ("display_name", "display_name_en", "description_zh", "description_en"):
        if not get(k):
            add("WARN", "BILINGUAL", "%s 缺失：双语字段实证 27/27 填写，利于跨语种唤起" % k)
    dn = get("display_name") or ""
    if dn and not re.search(r"[\u4e00-\u9fff]", dn):
        add("FAIL", "DN-ZH", "display_name 不含中文（用户项目纪律 U1：展示名必须中文）")
    # §7.5 非标准字段：跨平台可移植性差，不推荐照搬
    bad_fields = [f for f in NONSTANDARD_FIELDS if re.search(r"^%s:" % f, fm, re.M)]
    if bad_fields:
        add("WARN", "FIELD-NONSTD", "含非标准字段 %s（报告 §7.5：跨平台可移植性差，建议移入正文）"
            % ", ".join(bad_fields))
    else:
        add("PASS", "FIELD-NONSTD", "无非标准字段")

def main():
    ap = argparse.ArgumentParser(description="简介确定性检查器")
    ap.add_argument("--text", help="直接检查一条 description 文本")
    ap.add_argument("--file", help="检查一个 SKILL.md 的 frontmatter")
    args = ap.parse_args()
    if not args.text and not args.file:
        print("用法：desc_check.py --text \"简介草稿\" | --file SKILL.md 路径")
        sys.exit(2)
    if args.text:
        check_description(args.text)
    if args.file:
        check_frontmatter(args.file)
    n_fail = sum(1 for lv, _, _ in RESULTS if lv == "FAIL")
    n_warn = sum(1 for lv, _, _ in RESULTS if lv == "WARN")
    n_pass = sum(1 for lv, _, _ in RESULTS if lv == "PASS")
    for lv, code, msg in RESULTS:
        print("%s  %s  %s" % (lv, code, msg))
    print("== 汇总: PASS=%d WARN=%d FAIL=%d ==" % (n_pass, n_warn, n_fail))
    sys.exit(1 if n_fail else 0)

if __name__ == "__main__":
    main()

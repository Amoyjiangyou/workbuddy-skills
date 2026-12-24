#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""desc_layers.py —— 分层简介产出器（纯标准库，零第三方依赖）。

判据来源：智能体技能自进化与命名简介总报告 §10.1.4「分层简介」——
库内卡片一句话 / 详情正文 / 检索关键词 三层分别产出；§7.4 三段式
（能力句 / 触发句 / 边界句）；§8.5 实证样本写法。

职责：输入一个 SKILL.md（或一段能力陈述），按三层拆解并产出：
  L1 卡片层：一句话 ≤40 字，用于市场卡片/列表（能力句，动词开头）
  L2 详情层：三段式正文（能力 + 触发 + 边界），用于详情页
  L3 检索层：关键词列表（术语轨 + 白话轨 + 触发短语），用于路由命中

本脚本是"结构产出器"而非"文案生成器"——它从已有描述里抽取并重组三段，
不凭空编造能力。缺信息时如实标注 [待补]，不填充占位成"像真的"。

用法：
  python desc_layers.py --file SKILL.md
  python desc_layers.py --text "能力陈述…" --name my-skill
  python desc_layers.py --file SKILL.md --json out.json

退出码：0 = 产出成功；1 = 输入无可抽取内容；2 = 用法错。
"""
import argparse
import io
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ABILITY_RE = re.compile(
    r"(生成|产出|创建|构建|校验|审计|检查|检测|清理|扫描|检索|搜索|查重|评分|判级|"
    r"蒸馏|提炼|回灌|转换|压缩|解析|提取|设计|绘制|撰写|修复|定位|采集|归档|复盘)")
TRIGGER_RE = re.compile(r"(当用户说|触发词|触发|时使用|时启用|Use when|Triggers on)")
BOUNDARY_RE = re.compile(r"(不触发|不适用|不构成|不替代|不编造|不出具|不负责|Skip if|不作)")
DELIVERABLE_RE = re.compile(
    r"(报告|图标|清单|脚本|表格|教案|台账|日志|徽章|标志|页面|配置|研报|档案|"
    r"SVG|PNG|Excel|PPT|PDF|JSON|HTML|说明书|方案|模板|规格书|命名|简介|文档)")
# 术语轨（给 AI/GEO 检索）与白话轨（给人看）
TERM_RE = re.compile(
    r"(确定性|引擎|审计|校验|工作流|闭环|诊断|守卫|对账|口径|矢量|规格|矩阵|"
    r"检索友好|系列化|指纹|回归|拦截|调度|基线|护栏|完备|体系|蒸馏|幂等)")
PHRASE_RE = re.compile(r"「([^」]+)」")


def _split_sentences(text):
    return [s.strip() for s in re.split(r"[。！？；\n]+", text) if s.strip()]


def clean_body(body):
    """职责：剔除 SKILL.md 正文里的 markdown 结构噪音，只留可抽取的自然语言句子。

    背景：--file 早期版本把 body[:1500] 整段塞进抽取器，导致 '# 标题'、'## 触发条件'、
    '- 列表项'、表格行、代码块、@引用 全被当成能力句/触发句产出，示例词被污染。
    修法：按行过滤结构标记，再去行内反引号/链接，只返回干净正文。
    返回：str。"""
    out, in_code = [], False
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if not s or s.startswith("#") or s.startswith("|") or s.startswith(">"):
            continue
        if re.match(r"^[-*+]\s+", s) or re.match(r"^\d+\.\s+", s):
            # 列表项：去掉符号后保留正文（列表里常是真话术）
            s = re.sub(r"^(?:[-*+]|\d+\.)\s+", "", s)
        if not s or "@" in s[:3]:
            continue
        s = re.sub(r"`[^`]*`", "", s)          # 行内代码
        s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)  # markdown 链接
        s = s.replace("**", "").replace("__", "")  # 粗体/斜体标记
        s = re.sub(r"^@{0,1}[\w./-]+\s*", "", s)  # 残留 @引用 前缀
        s = re.sub(r"^[:：]\s*", "", s)          # 列表去符号后残留的冒号
        if s:
            out.append(s)
    return "\n".join(out)


def _frontmatter(path):
    t = io.open(path, encoding="utf-8").read()
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", t, re.S)
    if not m:
        return {}, t
    fm = {}
    for line in m.group(1).splitlines():
        mm = re.match(r"^([A-Za-z_][\w-]*):\s*(.+?)\s*$", line)
        if mm:
            fm[mm.group(1)] = mm.group(2).strip().strip('"')
    return fm, t[m.end():]


def build_layers(text, name=""):
    """职责：从描述文本抽三组句子，重组为三层。返回：dict。"""
    sents = _split_sentences(text)
    ability, trigger, boundary = [], [], []
    for s in sents:
        if BOUNDARY_RE.search(s):
            boundary.append(s)
        elif TRIGGER_RE.search(s):
            trigger.append(s)
        elif ABILITY_RE.search(s) or DELIVERABLE_RE.search(s):
            ability.append(s)

    # L1 卡片层：取首句能力句，压到 40 字内（动词开头优先）
    if ability:
        head = ability[0]
        card = head if len(head) <= 40 else head[:38] + "…"
    elif sents:
        card = sents[0][:40]
    else:
        card = "[待补] 无能力句可抽取"

    # L2 详情层：三段式（缺口如实标 [待补]，不编造）
    def clean(lines):
        return "；".join(lines[:3]) if lines else "[待补]"

    detail = {
        "能力句": clean(ability),
        "触发句": clean(trigger),
        "边界句": clean(boundary),
    }

    # L3 检索层：从全文抽术语 + 白话 + 触发短语
    terms = sorted(set(TERM_RE.findall(text)))[:8]
    phrases = PHRASE_RE.findall(text)[:8]
    deliverables = sorted(set(DELIVERABLE_RE.findall(text)))[:6]
    keywords = {
        "术语轨": terms or ["[待补] 术语轨"],
        "白话轨": deliverables or ["[待补] 白话轨"],
        "触发短语": phrases or ["[待补] 触发短语"],
    }

    # 覆盖率口径（分子/分母写清楚，便于对账）
    cov = {
        "能力句": 1 if ability else 0,
        "触发句": 1 if trigger else 0,
        "边界句": 1 if boundary else 0,
        "总句数": len(sents),
    }
    return {"name": name, "L1-卡片": card, "L2-详情": detail,
            "L3-检索": keywords, "覆盖": cov}


def main():
    ap = argparse.ArgumentParser(description="分层简介产出器（卡片/详情/检索三层）")
    ap.add_argument("--file", help="SKILL.md 路径")
    ap.add_argument("--text", help="直接给能力陈述文本")
    ap.add_argument("--name", default="")
    ap.add_argument("--json", dest="json_out", default="")
    args = ap.parse_args()
    if not args.file and not args.text:
        print("用法：desc_layers.py --file SKILL.md | --text \"能力陈述\"")
        return 2

    if args.file:
        fm, body = _frontmatter(args.file)
        text = fm.get("description", "") + "\n" + clean_body(body[:1500])
        name = args.name or fm.get("name", "")
    else:
        text = args.text
        name = args.name
    if not text.strip():
        print("FAIL 输入无可抽取内容")
        return 1

    result = build_layers(text, name)
    print("== 分层简介（报告 §10.1.4 / §7.4）==")
    print("L1 卡片层（≤40字）: %s" % result["L1-卡片"])
    print()
    print("L2 详情层（三段式）:")
    for k, v in result["L2-详情"].items():
        print("  %s: %s" % (k, v))
    print()
    print("L3 检索层:")
    for k, v in result["L3-检索"].items():
        print("  %s: %s" % (k, ", ".join(v)))
    print()
    c = result["覆盖"]
    print("覆盖: 能力%d/触发%d/边界%d（总句 %d）" %
          (c["能力句"], c["触发句"], c["边界句"], c["总句数"]))

    if args.json_out:
        Path(args.json_out).write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        print("机读报告: %s" % args.json_out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

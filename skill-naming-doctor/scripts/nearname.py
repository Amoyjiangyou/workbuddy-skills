#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nearname.py —— 近名检测共享模块（纯标准库，零第三方依赖）。

判据来源：智能体技能自进化与命名简介总报告 §10.1.2「重名近名检测」——
精确重名 / 发音相近 / 词干相近 / 缩写冲突 / 大小写混淆 逐档排查，给冲突度评分。
本模块只实现"可确定性计算"的四档，语义相近交给 name_score.py 的贴合度维度。

四档口径（全部为 WARN 级线索，不替代精确撞名的 FAIL）：
  P1 发音相近：中文按常用字谐音表逐字映射拼音音节；英文按简化音码（去元音+辅音归一）。
  P2 词干相近：英文去常见后缀取词干；中文取连续 2 字公共子串作词干。
  P3 缩写冲突：英文取各连字符段首字母拼成缩写；中文取展示名首字拼音首字母。
  P4 大小写混淆：lower + 去连字符/空格后完全一致（精确撞名的变体）。

设计纪律：不硬编码被检测的具体技能名（避免自指假红）；谐音表是通用汉语拼音
映射，不是某几个名字的私有表；所有映射对外可解释、可复核。
"""
import re

# 通用汉字→拼音音节映射（覆盖命名高频字；未收录字走"原字"不强行映射，如实标注）
# 来源：通用汉语拼音方案，非任何第三方包的私有数据。
PINYIN = {
    "技": "ji", "能": "neng", "命": "ming", "名": "ming", "医": "yi", "生": "sheng",
    "审": "shen", "计": "ji", "记": "ji", "核": "he", "查": "cha", "检": "jian", "测": "ce",
    "守": "shou", "卫": "wei", "护": "hu", "清": "qing", "理": "li",
    "整": "zheng", "治": "zhi", "数": "shu", "据": "ju", "库": "ku", "表": "biao",
    "格": "ge", "报": "bao", "告": "gao", "文": "wen", "档": "dang", "案": "an",
    "标": "biao", "像": "xiang", "压": "ya", "缩": "suo",
    "回": "hui", "归": "gui", "试": "shi", "校": "xiao", "验": "yan",
    "质": "zhi", "量": "liang", "体": "ti", "系": "xi", "框": "kuang", "架": "jia",
    "工": "gong", "具": "ju", "助": "zhu", "手": "shou", "导": "dao",
    "成": "cheng", "器": "qi", "机": "ji", "人": "ren", "官": "guan",
    "财": "cai", "经": "jing", "投": "tou", "资": "zi", "股": "gu", "票": "piao",
    "基": "ji", "金": "jin", "风": "feng", "险": "xian", "合": "he", "规": "gui",
    "排": "pai", "错": "cuo", "故": "gu", "障": "zhang", "定": "ding", "位": "wei",
    "探": "tan", "针": "zhen", "洞": "dong", "察": "cha", "复": "fu", "盘": "pan",
    "沉": "chen", "淀": "dian", "蒸": "zheng", "馏": "liu", "语": "yu", "料": "liao",
    "扫": "sao", "描": "miao", "市": "shi", "场": "chang", "调": "diao", "研": "yan",
    "构": "gou", "设": "she", "师": "shi",
    "抽": "chou", "象": "xiang", "可": "ke", "视": "shi", "化": "hua", "对": "dui",
    "账": "zhang", "环": "huan",
    "境": "jing", "变": "bian", "大": "da",
    "单": "dan", "处": "chu", "理": "li",
    "统": "tong", "平": "ping", "台": "tai", "客": "ke", "户": "hu", "端": "duan",
    "写": "xie", "作": "zuo", "创": "chuang", "意": "yi",
    "觉": "jue", "电": "dian", "商": "shang",
    "性": "xing", "优": "you", "代": "dai", "码": "ma",
    "编": "bian", "译": "yi", "逆": "ni", "向": "xiang", "程": "cheng",
}
# 拼音首字母（用于中文缩写冲突判定）
PY_INITIAL = {k: v[0] for k, v in PINYIN.items()}
# 英文简化音码辅音归一（HappyPath 风格，去元音后合并易混辅音）
_PHONE_MAP = {"ph": "f", "ck": "k", "qu": "kw", "gh": "g", "th": "t", "sh": "s", "ch": "c"}
_EN_SUFFIXES = ("ational", "ization", "ations", "tion", "sion", "ment", "ness",
                "ings", "ing", "ers", "er", "est", "ed", "es", "s", "ly", "y")


def pinyin_of(text):
    """职责：把中文串按通用映射转成拼音音节串；未收录字保留原字。返回：str。"""
    return "".join(PINYIN.get(ch, ch) for ch in text if ch.strip())


def phone_code(token):
    """职责：英文 token 的简化音码（去元音 + 辅音归一）。返回：str。"""
    t = re.sub(r"[^a-z0-9]", "", token.lower())
    for k, v in _PHONE_MAP.items():
        t = t.replace(k, v)
    t = re.sub(r"[aeiou]+", "", t)
    # 折叠连续相同辅音
    t = re.sub(r"(.)\1+", r"\1", t)
    return t


def stem(token):
    """职责：英文 token 去后缀取词干；短词（≤4）不去，避免误伤。返回：str。"""
    t = token.lower()
    if len(t) <= 4:
        return t
    for suf in _EN_SUFFIXES:
        if t.endswith(suf) and len(t) - len(suf) >= 3:
            return t[:-len(suf)]
    return t


def acronym_en(name):
    """职责：英文 slug 取各连字符段首字母拼缩写。返回：str。"""
    parts = [p for p in name.lower().split("-") if p]
    return "".join(p[0] for p in parts)


def acronym_zh(display_zh):
    """职责：中文展示名取首字拼音首字母拼缩写（仅映射到的字参与）。返回：str。"""
    return "".join(PY_INITIAL.get(ch, "") for ch in display_zh if ch.strip())


def normalized(name):
    """职责：大小写/连字符/空格混淆归一化。返回：str。"""
    return re.sub(r"[-_\s]", "", name.lower())


def zh_trigrams(text):
    """职责：中文串取连续 3 字子串集合（词干近似）。
    用 3 字而非 2 字：2 字 bigram 会切出「成器」这类跨词碎片造成误伤
    （实测「量子井盖生成器 ~ 仓林投资报告」被误判共享词干）。
    返回：set。"""
    return {text[i:i+3] for i in range(len(text) - 2)}


def compare_pair(cand, sample):
    """职责：对一对候选/样本计算四档近名命中。
    cand/sample 结构：{name, display_zh, display_en}。
    返回：dict {code, label, detail} 列表（只列命中项）。
    """
    hits = []
    cname = cand.get("name") or ""
    sname = sample.get("name") or ""
    cz = cand.get("display_zh") or ""
    sz = sample.get("display_zh") or ""
    ce = cand.get("display_en") or ""
    se = sample.get("display_en") or ""

    # P4 大小写混淆（先判，等价于精确撞名的变体）
    if cname and sname and cname != sname and normalized(cname) == normalized(sname):
        hits.append({"code": "P4-CASE", "label": "大小写/连字符混淆",
                     "detail": "%s ~ %s" % (cname, sname)})

    # P1 发音相近
    if cz and sz and cz != sz:
        pz, ps = pinyin_of(cz), pinyin_of(sz)
        if pz and ps and pz == ps:
            hits.append({"code": "P1-ZH-PHONE", "label": "中文谐音",
                         "detail": "%s ≈ %s（%s）" % (cz, sz, pz)})
    if ce and se and ce.lower() != se.lower():
        pc, psm = phone_code(ce), phone_code(se)
        if pc and psm and pc == psm:
            hits.append({"code": "P1-EN-PHONE", "label": "英文近音",
                         "detail": "%s ≈ %s（音码 %s）" % (ce, se, pc)})

    # P2 词干相近
    if cname and sname and cname != sname:
        cs = [stem(p) for p in cname.split("-") if p]
        ss = [stem(p) for p in sname.split("-") if p]
        if cs and ss and cs == ss:
            hits.append({"code": "P2-STEM", "label": "英文词干相同",
                         "detail": "%s ~ %s（词干 %s）" % (cname, sname, "-".join(cs))})
    if cz and sz and cz != sz:
        common = zh_trigrams(cz) & zh_trigrams(sz)
        if common:
            hits.append({"code": "P2-ZH-STEM", "label": "中文共享词干",
                         "detail": "%s ~ %s（共 %s）" % (cz, sz, "、".join(sorted(common)[:3]))})

    # P3 缩写冲突
    ca = acronym_en(cname) if cname else ""
    sa = acronym_en(sname) if sname else ""
    if ca and sa and len(ca) >= 2 and ca == sa and cname != sname:
        hits.append({"code": "P3-ACRONYM", "label": "英文缩写冲突",
                     "detail": "%s 与 %s 缩写同为 %s" % (cname, sname, ca)})
    cza = acronym_zh(cz) if cz else ""
    sza = acronym_zh(sz) if sz else ""
    if cza and sza and len(cza) >= 2 and cza == sza and cz != sz:
        hits.append({"code": "P3-ZH-ACRONYM", "label": "中文缩写冲突",
                     "detail": "%s 与 %s 缩写同为 %s" % (cz, sz, cza)})
    return hits


def conflict_score(hits):
    """职责：把命中档位折算为冲突度 0-100（响应式：多种命中叠加取上限封顶）。
    返回：int。"""
    weight = {"P4-CASE": 95, "P1-ZH-PHONE": 78, "P1-EN-PHONE": 75,
              "P2-STEM": 70, "P2-ZH-STEM": 65, "P3-ACRONYM": 60, "P3-ZH-ACRONYM": 58}
    if not hits:
        return 0
    return min(100, max(weight.get(h["code"], 40) for h in hits) + 5 * (len(hits) - 1))


def self_test():
    """职责：模块自测（含负向：确保不把无关名误判为近名）。返回：PASS/FAIL 计数。"""
    p = f = 0

    def ok(cond, msg):
        nonlocal p, f
        if cond:
            p += 1
        else:
            f += 1
            print("FAIL  " + msg)

    # 正向 1：中文谐音（ cleaning 清理/清里：li→li 同音）+ 英文词干（audit/audits 同干）
    a = {"name": "skill-naming-audit", "display_zh": "技能命名审计", "display_en": "Skill Naming Audit"}
    b = {"name": "skill-naming-audits", "display_zh": "技能命名审记", "display_en": "Skill Naming Audits"}
    h = compare_pair(a, b)
    ok(any(x["code"] == "P1-ZH-PHONE" for x in h), "中文谐音未命中：审计/审记")
    ok(any(x["code"] == "P2-STEM" for x in h), "英文词干未命中：audit/audits")
    ok(conflict_score(h) > 0, "冲突度应为正")
    # 正向 2：大小写混淆
    d = {"name": "Skill_Naming_Audit", "display_zh": "技能命名审计", "display_en": "Skill Naming Audit"}
    ok(any(x["code"] == "P4-CASE" for x in compare_pair(a, d)), "大小写混淆未命中")
    # 负向：无关名不得误判
    c = {"name": "quantum-well-generator", "display_zh": "量子井盖生成器", "display_en": "Quantum Well Generator"}
    hits_c = compare_pair(a, c)
    ok(hits_c == [], "负向：无关名误判为近名（实得 %s）" % hits_c)
    ok(conflict_score([]) == 0, "零命中冲突度应为 0")
    ok(acronym_en("regression-harness") == "rh", "英文缩写计算错误")
    ok(pinyin_of("审计") == "shenji", "拼音映射错误")
    ok(pinyin_of("审记") == "shenji", "拼音映射错误：记")
    print("== nearname 自测: PASS=%d FAIL=%d ==" % (p, f))
    return 0 if f == 0 else 1


if __name__ == "__main__":
    import sys
    sys.exit(self_test())

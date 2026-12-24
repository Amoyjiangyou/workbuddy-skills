#!/usr/bin/env python3
"""版权特征库：许可证类型 → 权利/义务判定，每条带条款出处，可手算复核。

不联网、不猜。库是封闭事实集，判定是可复查的查表，不是模型推理——
「CC BY-NC 4.0 能不能商用」是有确定答案的事实，不该每次问一遍模型。

判定轴（与授权结论单口径一致）：
  commercial   商用  yes / no / unknown
  attribution  署名  required / not-required / unknown
  derivative   改编  allowed / prohibited / unknown
  share_alike  传染  true / false

匹配策略按「族 + 标记」而不是穷举版本号：
  含 NC（NonCommercial/非商业）→ 禁商用；含 ND（NoDerivatives）→ 禁改编；
  含 SA（ShareAlike）→ 传染；CC0/PDM/公共领域 → 全放行。
  版本号（2.0/3.0/4.0）不影响这四条判定，故不逐个列版本。

来源归属交叉校验（SOURCES）：
  凭证写「许可: X」而来源域名是某图库 → 核 X 是否与该库默认授权族一致。
  不一致就报冲突，交人工回来源页确认——这是凭证写错/贴错的最常见形态。

用法：
    python license_profile.py --license "CC BY-NC 4.0"
    python license_profile.py --license "Creative Commons Attribution 4.0" --use commercial
    python license_profile.py --license "CC BY 4.0" --source https://unsplash.com/photos/abc
    python license_profile.py --table            # 打印全表
    python license_profile.py --sources          # 打印已知来源表
退出码: 0 = 查表成功；1 = 无法识别（UNKNOWN，需人工确认）；2 = 用法错误。

依据以官方条款为准，本库附出处链接供复查；条款解释仍有争议时以官方原文为准。
"""
import sys
import re
import json
import argparse

CC = "https://creativecommons.org/licenses/"
REF = {
    "cc0": CC + "publicdomain/zero/1.0/",
    "pdm": CC + "publicdomain/mark/1.0/",
    "cc-by": CC + "by/4.0/",
    "cc-by-sa": CC + "by-sa/4.0/",
    "cc-by-nd": CC + "by-nd/4.0/",
    "cc-by-nc": CC + "by-nc/4.0/",
    "cc-by-nc-sa": CC + "by-nc-sa/4.0/",
    "cc-by-nc-nd": CC + "by-nc-nd/4.0/",
    "unsplash": "https://unsplash.com/license",
    "pexels": "https://www.pexels.com/license/",
    "pixabay": "https://pixabay.com/service/license-summary/",
    "freepik": "https://www.freepik.com/legal/terms-of-use",
    "adobe": "https://stock.adobe.com/license-terms",
    "shutterstock": "https://www.shutterstock.com/license",
    "getty": "https://www.gettyimages.com/eula-content",
    "ofl": "https://openfontlicense.org/",
    "apache": "https://www.apache.org/licenses/LICENSE-2.0",
    "proprietary": "（供应商授权书为准，本库不代解释）",
}

# license_family, commercial, attribution, derivative, share_alike
LICENSES = {
    "CC0 1.0":      ("CC0 公有领域贡献", "yes", "not-required", "allowed", False, REF["cc0"]),
    "PDM 1.0":      ("公共领域标记", "yes", "not-required", "allowed", False, REF["pdm"]),
    "CC BY":        ("CC 署名", "yes", "required", "allowed", False, REF["cc-by"]),
    "CC BY-SA":     ("CC 署名-相同方式共享", "yes", "required", "allowed", True, REF["cc-by-sa"]),
    "CC BY-ND":     ("CC 署名-禁止演绎", "yes", "required", "prohibited", False, REF["cc-by-nd"]),
    "CC BY-NC":     ("CC 署名-非商业", "no", "required", "allowed", False, REF["cc-by-nc"]),
    "CC BY-NC-SA":  ("CC 署名-非商业-相同方式共享", "no", "required", "allowed", True, REF["cc-by-nc-sa"]),
    "CC BY-NC-ND":  ("CC 署名-非商业-禁止演绎", "no", "required", "prohibited", False, REF["cc-by-nc-nd"]),
    "Unsplash License": ("Unsplash 自有许可", "yes", "not-required", "allowed", False, REF["unsplash"]),
    "Pexels License":   ("Pexels 自有许可", "yes", "not-required", "allowed", False, REF["pexels"]),
    "Pixabay License":  ("Pixabay 内容许可", "yes", "not-required", "allowed", False, REF["pixabay"]),
    "Freepik 免费(需署名)": ("Freepik 免费档", "yes", "required", "allowed", False, REF["freepik"]),
    "Adobe Stock 标准": ("Adobe Stock 标准授权", "yes", "not-required", "allowed", False, REF["adobe"]),
    "Shutterstock 标准": ("Shutterstock 标准授权", "yes", "not-required", "allowed", False, REF["shutterstock"]),
    "Getty 标准":   ("Getty 标准/免版税授权", "yes", "not-required", "allowed", False, REF["getty"]),
    "SIL OFL":      ("SIL 开放字体许可", "yes", "required", "allowed", True, REF["ofl"]),
    "Apache 2.0":   ("Apache 2.0", "yes", "required", "allowed", False, REF["apache"]),
    "MIT":          ("MIT", "yes", "required", "allowed", False, "https://opensource.org/license/mit"),
}

# SPDX 官方许可 ID（github.com/spdx/license-list-data，745 条，CC0 发布）→ 本库族。
# 只做 ID 归族：版本号与地区移植版（-AT/-AU/-DE/-IGO/-NL/-US）不影响四条判定。
SPDX_EXACT = {
    "CC0-1.0": "CC0 1.0",
    "PDDL-1.0": "PDM 1.0",
    "CC-PDDC": "PDM 1.0",
    "OFL-1.1": "SIL OFL",
    "OFL-1.0": "SIL OFL",
    "APACHE-2.0": "Apache 2.0",
    "MIT": "MIT",
}


def spdx_alias(sid):
    """SPDX ID → 本库标准名。识别不了返回 None（不臆测）。"""
    s = str(sid or "").strip().upper()
    if s in SPDX_EXACT:
        return SPDX_EXACT[s]
    if s.startswith("CC-BY"):
        parts = s.split("-")
        nc, nd, sa = "NC" in parts, "ND" in parts, "SA" in parts
        canon = "CC BY" + ("-NC" if nc else "") + ("-ND" if nd else "") + ("-SA" if sa else "")
        return canon if canon in LICENSES else None
    return None

# 域名 → (平台名, 该平台默认授权族, 默认是否需署名, 出处, 授权链层级)
# 授权链层级是第 6 层判定的依据：只有 official 能作授权来源，
# 聚合站/搬运号/网盘标注的「免费商用」不构成授权链。
SOURCES = {
    "unsplash.com": ("Unsplash", "Unsplash License", "not-required", REF["unsplash"], "official"),
    "pexels.com": ("Pexels", "Pexels License", "not-required", REF["pexels"], "official"),
    "pixabay.com": ("Pixabay", "Pixabay License", "not-required", REF["pixabay"], "official"),
    "freepik.com": ("Freepik", "Freepik 免费(需署名)", "required", REF["freepik"], "official"),
    "stock.adobe.com": ("Adobe Stock", "Adobe Stock 标准", "not-required", REF["adobe"], "official"),
    "shutterstock.com": ("Shutterstock", "Shutterstock 标准", "not-required", REF["shutterstock"], "official"),
    "gettyimages.com": ("Getty Images", "Getty 标准", "not-required", REF["getty"], "official"),
    "istockphoto.com": ("iStock", "Getty 标准", "not-required", REF["getty"], "official"),
    "fonts.google.com": ("Google Fonts", "SIL OFL", "required", REF["ofl"], "official"),
    "creativecommons.org": ("CC 官方页", None, None, CC, "reference"),
}


def normalize(name):
    """归一化：去 LICENSE 字样、连字符变空格、压空格、转大写。"""
    s = str(name or "").upper()
    s = s.replace("CREATIVE COMMONS", "CC").replace("LICENSE", " ")
    s = re.sub(r"[\-_/]+", " ", s)
    s = re.sub(r"\b\d+(\.\d+)?\b", " ", s)      # 版本号不影响四条判定
    return re.sub(r"\s+", " ", s).strip()


def _prof(canon, family, com, attr, der, sa, ref, note=""):
    return {"license": canon, "family": family, "commercial": com,
            "attribution": attr, "derivative": der, "share_alike": sa,
            "ref": ref, "note": note}


def lookup(name):
    """许可证名 → 特征档案。识别不了返回 None（不臆测）。"""
    s = normalize(name)
    if not s:
        return None
    # 非 CC 的具名许可先匹配，避免 "UNSPLASH LICENSE" 被 CC 规则绕过
    named = [
        ("UNSPLASH", "Unsplash License"),
        ("PEXELS", "Pexels License"),
        ("PIXABAY", "Pixabay License"),
        ("FREEPIK", "Freepik 免费(需署名)"),
        ("ADOBE", "Adobe Stock 标准"),
        ("SHUTTER", "Shutterstock 标准"),
        ("GETTY", "Getty 标准"),
        ("ISTOCK", "Getty 标准"),
        ("OFL", "SIL OFL"),
        ("OPEN FONT", "SIL OFL"),
        ("APACHE", "Apache 2.0"),
    ]
    for key, canon in named:
        if key in s:
            f, c, a, d, sa, r = LICENSES[canon]
            return _prof(canon, f, c, a, d, sa, r)

    if "CC0" in s or "ZERO" in s:
        f, c, a, d, sa, r = LICENSES["CC0 1.0"]
        return _prof("CC0 1.0", f, c, a, d, sa, r)
    if "PDM" in s or "PUBLIC DOMAIN" in s or "公共领域" in s:
        f, c, a, d, sa, r = LICENSES["PDM 1.0"]
        return _prof("PDM 1.0", f, c, a, d, sa, r)
    if "CC" in s or "非商业" in s or "NONCOMMERCIAL" in s:
        nc = ("NC" in s.split() or "NONCOMMERCIAL" in s or "非商业" in s
              or "NON COMMERCIAL" in s)
        nd = ("ND" in s.split() or "NODERIV" in s or "NO DERIV" in s or "禁止改编" in s)
        sa = ("SA" in s.split() or "SHAREALIKE" in s or "相同方式共享" in s)
        key = "CC BY" + ("-NC" if nc else "") + ("-SA" if sa and nc else "") \
              + ("-ND" if nd and not sa else "") + ("-SA" if sa and not nc else "")
        if key not in LICENSES:
            key = ("CC BY" + ("-NC" if nc else "") + ("-ND" if nd else "")
                   + ("-SA" if sa else ""))
        if key in LICENSES:
            f, c, a, d, saa, r = LICENSES[key]
            return _prof(key, f, c, a, d, saa, r)
    return None


def judge(name, use="commercial"):
    """按用途判定。返回 (verdict, reasons[], profile)。

    verdict: PASS / FAIL / UNKNOWN —— 与结论单同口径。
    reasons 带前缀：[结论] 可用性 / [义务] 必须履行 / [提示] 仅在特定用途生效。
    """
    p = lookup(name)
    if p is None:
        return "UNKNOWN", ["许可名无法识别（%s）：回来源页确认许可原文，不臆测" % (name or "空")], None
    reasons, fail = [], False
    if use in ("commercial", "commercial-derivative"):
        if p["commercial"] == "no":
            reasons.append("[结论] 该许可禁止商用")
            fail = True
        elif p["commercial"] == "yes":
            reasons.append("[结论] 允许商用")
    if use == "commercial-derivative" and p["derivative"] == "prohibited":
        reasons.append("[结论] 该许可禁止改编")
        fail = True
    elif p["derivative"] == "prohibited" and use == "commercial":
        reasons.append("[提示] 禁止改编（仅影响二创用途，原样投放不受限）")
    if p["attribution"] == "required":
        reasons.append("[义务] 须署名：落不到位即违约")
    if p["share_alike"]:
        reasons.append("[义务] 传染：衍生作品须以同协议发布")
    return ("FAIL" if fail else "PASS"), reasons, p


def source_of(url):
    """来源 URL → 平台档案。只做域名级匹配，不打开链接。"""
    s = str(url or "").lower()
    for host, (plat, lic, attr, ref, trust) in SOURCES.items():
        if host in s:
            return {"platform": plat, "default_license": lic,
                    "default_attribution": attr, "ref": ref, "trust": trust}
    return None


def cross_check(license_name, source_url):
    """凭证许可 vs 来源平台默认授权族 —— 归属交叉校验。

    返回 (status, msg)：status ∈ OK / CONFLICT / UNVERIFIED / NO_SOURCE
    """
    src = source_of(source_url)
    if not source_url:
        return "NO_SOURCE", "凭证未登记来源页：授权链断在第一环，归属无法查实"
    if src is None:
        return "UNVERIFIED", ("来源不在已知权利人/经销商域内（%s）：按凭证许可临时采信，"
                              "归属须回权利人页核实——聚合站、搬运号、网盘合集标注的"
                              "「免费商用」不构成授权链" % source_url)
    if src["trust"] == "reference":
        return "UNVERIFIED", "%s 是许可说明页，不作素材来源——需登记素材在权利人站的原始页" % src["platform"]
    p, s = lookup(license_name), lookup(src["default_license"])
    if p is None:
        return "UNVERIFIED", "凭证许可无法识别，无法与 %s 默认授权比对" % src["platform"]
    if p["license"] == s["license"]:
        return "OK", "凭证许可与 %s 默认授权一致（%s）" % (src["platform"], p["license"])
    if p["commercial"] != s["commercial"]:
        return "CONFLICT", ("凭证写 %s（%s），但 %s 素材默认按 %s 授权（%s）——两者对商用结论相反，回来源页确认"
                            % (p["license"], "可商用" if p["commercial"] == "yes" else "禁商用",
                               src["platform"], s["license"],
                               "可商用" if s["commercial"] == "yes" else "禁商用"))
    # 商用结论相同、仅义务不同：不构成矛盾，仅提示核原文，不降结论档
    return "NOTE", ("凭证写 %s，%s 默认按 %s 授权——同为可商用，署名/改编义务按来源页原文核对"
                    % (p["license"], src["platform"], s["license"]))


# ---------------- 收费风险与补救路径（客户知情用） ----------------
# 价格只给形态与区间，最终以官方报价为准——本库不代报价、不代采购。

def _cc_risk(canon):
    nc, nd, sa = "-NC" in canon, "-ND" in canon, "-SA" in canon
    caps, traps = ["无数量与媒体限制（CC 不做发行量上限）"], []
    if nc:
        traps.append("禁商用：任何以盈利为目的的投放（含带货、付费内容、商品图）都不覆盖")
    if nd:
        traps.append("禁改编：裁剪/调色/叠字/合成都可能被认定为演绎，投放前需确认改动幅度")
    if sa:
        traps.append("传染：衍生作品须以同协议发布，可能污染客户的闭源物料")
    traps.append("署名漏了即违约：CC 授权在违反条款时自动终止，补署名需按许可要求补正")
    traps.append("CC 只覆盖版权，肖像权/商标/场所许可需另核")
    lic_url = canon.replace(" ", "-").replace("CC-", "by-").lower() if canon != "CC BY" else "by"
    grants = ("免费，仅限非商业用途" if nc else "免费商用") + "、须署名"
    if nd:
        grants += "、禁改编"
    if sa:
        grants += "、须同协议共享"
    return {
        "grants": grants,
        "caps": caps,
        "traps": traps,
        "remedy": ("换可商用替换件：Unsplash/Pexels/Pixabay（免费，禁转售原图与汇编）；"
                   "或到 stock.adobe.com / shutterstock.com 单件购买（约 $10–30/张）"
                   if nc else
                   "义务可履行：按许可要求在图注/片尾署名；需免署名则换 Unsplash/Pexels 类许可或购买商业授权"),
    }


FEE_RISKS = {}
for _canon in ("CC0 1.0", "PDM 1.0"):
    FEE_RISKS[_canon] = {
        "grants": "免费、可商用、无需署名、可改编",
        "caps": ["无发行量上限", "不得主张作者身份或暗示背书"],
        "traps": ["CC0 不覆盖肖像权、商标权、隐私权——人像与品牌物料仍需单独授权",
                  "把 CC0 素材汇编成竞品图库出售可能触及反不正当竞争，而非版权"],
        "remedy": "无需补授权；若涉人像/商标，取得模特 release 或品牌许可",
    }
for _canon in ("CC BY", "CC BY-SA", "CC BY-ND", "CC BY-NC",
               "CC BY-NC-SA", "CC BY-NC-ND"):
    FEE_RISKS[_canon] = _cc_risk(_canon)

FEE_RISKS.update({
    "Unsplash License": {
        "grants": "免费商用、无需署名（作者要求时须署名）、可改编",
        "caps": ["禁止转售未修改的原图", "禁止把素材汇编成同类图库服务"],
        "traps": ["Unsplash+ 是付费档：带 + 标识的素材需订阅，免费条款不覆盖",
                  "不得暗示作者或图中人物为产品背书",
                  "人像可辨识画面用于商业广告需自行取得肖像许可"],
        "remedy": "免费条款内可直接用；需免署名/高分辨率/独占 → Unsplash+ 订阅或购买商业授权",
    },
    "Pexels License": {
        "grants": "免费商用、无需署名、可改编",
        "caps": ["禁止转售未修改的原图", "禁止汇编成竞品图库", "不得暗示人物背书"],
        "traps": ["可辨识人物用于广告/敏感用途需肖像许可",
                  "素材中出现的商标、艺术品、地标建筑不在 Pexels 授权内"],
        "remedy": "免费条款内可直接用；超范围 → 购买商业图库授权（Adobe Stock/Shutterstock）",
    },
    "Pixabay License": {
        "grants": "免费商用、无需署名、可改编",
        "caps": ["禁止转售/分发未修改原图", "禁止汇编成竞品图库"],
        "traps": ["部分素材为 CC0 之外的自有许可，逐件确认", "人物与商标同样不覆盖"],
        "remedy": "免费条款内可直接用；超范围 → 商业图库购买",
    },
    "Freepik 免费(需署名)": {
        "grants": "免费商用（必须署名 Freepik）",
        "caps": ["免费档必须署名，漏署名即违约", "部分素材属 Premium 档，免费账户不可用"],
        "traps": ["去署名需升级 Premium 订阅（约 ¥30–80/月，以官网为准）",
                  "免费档每日下载额度有限，超额需等待或订阅",
                  "AI 生成素材的商用条款与普通素材不同，需单独确认"],
        "remedy": "补署名，或升级 Freepik Premium 取得免署名商用权；换件 → Unsplash/Pexels 免署名免费",
    },
    "Adobe Stock 标准": {
        "grants": "永久商用授权（订阅期内或单件购买取得）",
        "caps": ["印刷/商品分发上限 50 万份", "不得转售原图或模板", "敏感用途（政治/医药/成人）需扩展授权"],
        "traps": ["扩展授权（Enhanced）另计价，常为标准授权数倍——转售商品/超量印刷必须补",
                  "订阅到期后不能继续下载新素材（已下载并使用的素材授权不失效）",
                  "AI 训练/生成用途不在标准授权内",
                  "credit 包有有效期，过期作废"],
        "remedy": "超范围 → 购买 Enhanced 扩展授权（按用途报价）；缺件 → stock.adobe.com 单件购买（约 $10–30/张）或订阅（约 ¥200–500/月）",
    },
    "Shutterstock 标准": {
        "grants": "永久商用授权（订阅或按张购买取得）",
        "caps": ["印刷/产品分发上限 50 万份", "转售商品需 Enhanced 授权"],
        "traps": ["按张计费包有有效期，未用额度过期作废",
                  "Enhanced 授权另计价，转售类商品必须升级",
                  "订阅期内下载量有额度上限，超额按件加收"],
        "remedy": "升级 Enhanced；缺件 → shutterstock.com 按张或订阅购买",
    },
    "Getty 标准": {
        "grants": "免版税（RF）标准授权永久；管理式授权（RM）按用途/地域/期限计价",
        "caps": ["RF 不得转售、不得用于敏感用途", "RM 严格限定用途、地域、期限与发行量"],
        "traps": ["RM 素材超范围使用（换媒体/扩地域/延长投放）必须补费，价格随用途浮动",
                  "编辑用途（Editorial）素材不得用于商业广告——这是最常见的高额索赔点",
                  "iStock 与 Getty 档位不同，条款不可互推"],
        "remedy": "确认是 RF 还是 Editorial/RM；超范围 → 联系 Getty 补授权（按用途报价）；商用替换 → Adobe Stock/Shutterstock",
    },
    "SIL OFL": {
        "grants": "免费商用、可嵌入、可再分发（保留版权声明与许可文本）",
        "caps": ["不得单独售卖字体文件本身", "修改后不得使用原保留字体名（Reserved Font Name）"],
        "traps": ["网页字体（@font-face）与 App 嵌入都在 OFL 允许范围，但必须随附许可文本",
                  "部分商用字体是 OFL + 附加限制，需读字体自带的 OFL.txt"],
        "remedy": "随附许可文本即可；需改名字体 → 遵守 Reserved Font Name 条款",
    },
    "Apache 2.0": {
        "grants": "免费商用、可修改、可再分发",
        "caps": ["须保留版权与许可声明", "须标注修改过的文件"],
        "traps": ["专利授权随分发终止（起诉对方专利侵权则授权终止）", "商标权不在授权范围内"],
        "remedy": "随附 LICENSE 与 NOTICE 即可",
    },
})


# 判赔量级参考：每个数字都带可回溯出处；无官方出处的区间一律不收。
# 出处性质：一手＝法院调研报告/法院公开口径/可查案号；二手营销稿不得挂法院名。
DAMAGES_REF = (
    "单张摄影作品判赔中位数约 800 元、均值 867 元，区间 300–4000 元"
    "（北京互联网法院《涉网图片类著作权案件调研报告》2020-07）；"
    "广州互联网法院 2020 年公开梯度为 350/600/900/1500/2800 元；"
    "个案可至 2500 元（(2025)粤0192民初18183号）、800 元（(2025)粤0192民初1138号）；"
    "调解常按图片市场许可使用费定（沈阳高新区法院 90 件系列调解案 900 元/件，"
    "入选最高法多元解纷案例库；同院判决案 (2021)辽0192民初3538号 亦判 900 元但未入库，"
    "二者不可混称）；"
    "授权链完整与否直接决定是否侵权（天津和平区法院 2025-10-31 一审：149 张中 1 张侵权、"
    "148 张因分销链完整不侵权；判决书未公开收录，数字据多源报道与平台声明）；"
    "CC 类违约以禁令/违约金为主，损害赔偿常因难以证明损害被驳回（Curry v. Audax，荷兰 2006）。"
)


def risk_of(name):
    """许可名 → 收费风险与补救档案。识别不了返回 None。"""
    p = lookup(name)
    if p is None:
        return None
    r = FEE_RISKS.get(p["license"])
    if r is None:
        return None
    out = dict(r)
    out["license"] = p["license"]
    out["ref"] = p["ref"]
    return out


def main():
    ap = argparse.ArgumentParser(
        prog="license_profile.py",
        description="版权特征库：许可类型 → 商用/署名/改编判定，带条款出处。")
    ap.add_argument("--license", default=None, help="许可证名称（中文/英文/缩写都可）")
    ap.add_argument("--use", default="commercial",
                    choices=["commercial", "commercial-derivative", "editorial", "personal"],
                    help="用途：商用/商用且改编/编辑用途/个人用途")
    ap.add_argument("--source", default=None, help="来源页 URL（做归属交叉校验）")
    ap.add_argument("--table", action="store_true", help="打印许可判定全表")
    ap.add_argument("--sources", action="store_true", help="打印已知来源平台表")
    ap.add_argument("--risk", action="store_true",
                    help="输出该许可的收费风险与补救路径（客户知情用）")
    ap.add_argument("--json", action="store_true", help="机器可读输出")
    args = ap.parse_args()

    if args.table:
        print("%-24s %-8s %-13s %-11s %-6s %s"
              % ("许可", "商用", "署名", "改编", "传染", "出处"))
        for k, (f, c, a, d, sa, r) in LICENSES.items():
            print("%-24s %-8s %-13s %-11s %-6s %s"
                  % (k, {"yes": "可", "no": "禁"}[c], a, d,
                     "是" if sa else "否", r))
        print("\n匹配按族+标记（NC/ND/SA），版本号不影响判定；未识别 → UNKNOWN 须人工确认。")
        return
    if args.sources:
        print("%-20s %-14s %-22s %-14s %s" % ("域名", "平台", "默认授权", "默认署名", "授权链"))
        for h, (p, l, a, r, tr) in SOURCES.items():
            print("%-20s %-14s %-22s %-14s %s"
                  % (h, p, l or "（说明页）", a or "-",
                     {"official": "权利人/官方", "reference": "说明页"}.get(tr, tr)))
        print("\n非 official 域名的「免费商用」标注不构成授权链，必须回权利人页核实。")
        return
    if not args.license:
        print("用法：--license \"CC BY 4.0\" [--use commercial] [--source URL] [--risk] | --table | --sources")
        sys.exit(2)

    if args.risk:
        r = risk_of(args.license)
        if r is None:
            print("该许可未收录收费风险档：%s（需人工确认，不臆测价格与条款）" % args.license)
            sys.exit(1)
        print("许可：%s —— %s" % (r["license"], r["grants"]))
        print("授权边界：")
        for c in r["caps"]:
            print("  ·", c)
        print("收费陷阱（客户须知情）：")
        for t in r["traps"]:
            print("  ·", t)
        print("补救路径：%s" % r["remedy"])
        print("出处：%s" % r["ref"])
        print("注：价格形态为公开档位概括，最终以官方报价为准；本库不代报价、不代采购。")
        sys.exit(0)

    verdict, reasons, prof = judge(args.license, args.use)
    cx = cross_check(args.license, args.source) if args.source else None
    if args.json:
        print(json.dumps({"verdict": verdict, "reasons": reasons, "profile": prof,
                          "cross_check": ({"status": cx[0], "msg": cx[1]} if cx else None)},
                         ensure_ascii=False, indent=2))
    else:
        print("许可：%s → %s" % (args.license, prof["license"] if prof else "无法识别"))
        print("判定（用途 %s）：%s" % (args.use, verdict))
        for r in reasons:
            print("  ·", r)
        if prof:
            print("  出处：%s" % prof["ref"])
        if cx:
            print("归属交叉校验：%s — %s" % (cx[0], cx[1]))
    sys.exit(0 if verdict != "UNKNOWN" else 1)


if __name__ == "__main__":
    main()

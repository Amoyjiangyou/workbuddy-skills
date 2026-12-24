# -*- coding: utf-8 -*-
"""brand_check.py — 品牌候选名校验（纯标准库，确定性）。

对品牌候选名做：长度红线、非法字符、竞品精确撞名（FAIL）、
相似度 WARN、广告法极限词 WARN。不查商标库（输出固定免责提示）。

用法:
  python brand_check.py --name "候选名" --competitors "名1,名2" [--json] [--similar 0.72]
退出码: 0 通过（仅告警也算过）/ 1 判级不通过 / 2 参数或输入有误
"""
import argparse, json, re, sys

NAME_LIMIT = 15        # 中文展示名上限（按字符数，英文逐字母 1）
SIMILAR_WARN = 0.72    # 与竞品名相似度告警线
ILLEGAL_CHARS = set(':*?"<>|\\')
ABSOLUTE_WORDS = ["国家级", "最高级", "顶级", "第一品牌", "官方认证", "全网第一",
                  "宇宙第一", "史上最", "100%", "绝对"]  # 广告法极限词常见样例


def similarity(a, b):
    """字符 bigram Jaccard 相似度（0-1）。自实现，不依赖 difflib。"""
    a = a.lower().replace(" ", "")
    b = b.lower().replace(" ", "")
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ga = {a[i:i + 2] for i in range(len(a) - 1)} if len(a) > 1 else {a}
    gb = {b[i:i + 2] for i in range(len(b) - 1)} if len(b) > 1 else {b}
    union = len(ga | gb)
    return len(ga & gb) / union if union else 0.0


def check(name, competitors, similar_line):
    findings = []  # (level, code, msg)
    clean = name.strip()

    if not clean:
        findings.append(("FAIL", "EMPTY", "候选名为空"))
        return findings
    if len(clean) > NAME_LIMIT:
        findings.append(("FAIL", "LENGTH", "超长 %d 字符 > %d（按字符数计）"
                         % (len(clean), NAME_LIMIT)))
    bad = [c for c in clean if c in ILLEGAL_CHARS]
    if bad:
        findings.append(("FAIL", "CHARS", "含非法字符 %s" % "".join(sorted(bad))))
    if re.search(r"\.{2,}", clean) or clean.endswith("."):
        findings.append(("FAIL", "DOTS", "含连续点或以点结尾"))

    for c in competitors:
        if c.strip().lower() == clean.lower():
            findings.append(("FAIL", "DUP", "与竞品名精确撞名：%s" % c))
            break
    best, best_ratio = "", 0.0
    for c in competitors:
        r = similarity(clean, c.strip())
        if r > best_ratio:
            best, best_ratio = c, r
    if best and best_ratio >= similar_line:
        findings.append(("WARN", "SIMILAR", "与竞品「%s」相似度 %.2f ≥ %.2f——加角色词/场景词拉开"
                         % (best, best_ratio, similar_line)))

    hits = [w for w in ABSOLUTE_WORDS if w in clean]
    if hits:
        findings.append(("WARN", "ABSOLUTE", "含广告法极限词 %s——平台与市监风险" % ",".join(hits)))

    findings.append(("INFO", "TRADEMARK", "本校验不查商标库，不构成商标检索；注册前必须查官方商标数据库"))
    return findings


def main():
    ap = argparse.ArgumentParser(description="品牌候选名校验")
    ap.add_argument("--name", required=True, help="待检品牌名")
    ap.add_argument("--competitors", help="逗号分隔竞品名（用于撞名/相似度）")
    ap.add_argument("--competitors-file", help="JSON 文件（list）")
    ap.add_argument("--similar", type=float, default=SIMILAR_WARN)
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    args = ap.parse_args()

    comps = []
    if args.competitors_file:
        comps = [str(x).strip() for x in json.load(
            open(args.competitors_file, encoding="utf-8")) if str(x).strip()]
    elif args.competitors:
        comps = [x.strip() for x in args.competitors.split(",") if x.strip()]

    res = check(args.name, comps, args.similar)
    has_fail = any(lv == "FAIL" for lv, _, _ in res)
    if args.json:
        print(json.dumps({
            "name": args.name, "verdict": "FAIL" if has_fail else "PASS",
            "findings": [{"level": lv, "code": c, "msg": m} for lv, c, m in res],
        }, ensure_ascii=False, indent=2))
    else:
        for lv, c, m in res:
            print("%-5s %-9s %s" % (lv, c, m))
        print("结论: %s" % ("FAIL" if has_fail else "PASS"))
    return 1 if has_fail else 0


if __name__ == "__main__":
    sys.exit(main())

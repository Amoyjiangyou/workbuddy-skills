#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dup_check.py —— 技能/专家命名查重（纯标准库）。

职责：候选名上架前对照语料库（references/naming-corpus.json，本机已装 + 市场候选
样本）做三档查重，避免"撞名上架"与"检索被同族稀释"：
  D1 精确撞名：name 或 display_name 与样本完全一致 → FAIL
  D2 同前缀/包含：与样本共享 family 前缀，或被样本名包含/包含样本名 → WARN
  D3 相似度：display_name 与样本 difflib 相似度 ≥ 0.72 → WARN（附最高相似样本名）
  D4 近名四档（报告 §10.1.2）：发音相近/词干相近/缩写冲突/大小写混淆 → WARN + 冲突度评分

用法：
  python dup_check.py --name my-skill --display-zh "我的技能" [--display-en "My Skill"]
      [--corpus references/naming-corpus.json]

中英文名分别查重：display_zh 对照库内 display_name，display_en 对照库内 display_name_en
（市场候选样本多数无英文名字段，仅对有该字段的样本判定，汇报实际对照数）。

退出码：0 = 无 FAIL（WARN 允许）；1 = 有 FAIL；2 = 用法/语料缺失。
"""
import argparse
import difflib
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nearname  # noqa: E402  近名四档共享模块（报告 §10.1.2）

RESULTS = []
def add(level, code, msg):
    RESULTS.append((level, code, msg))


def load_corpus(path):
    p = Path(path)
    if not p.is_file():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    return data.get("samples", [])


def family_prefix(name):
    return name.split("-")[0] if name else ""


def main():
    ap = argparse.ArgumentParser(description="命名查重（对照语料库）")
    ap.add_argument("--name", required=True, help="候选 name（英文 slug）")
    ap.add_argument("--display-zh", required=True, help="候选中文展示名")
    ap.add_argument("--display-en", default="", help="候选英文展示名（双语查重）")
    ap.add_argument("--corpus", default=str(Path(__file__).resolve().parent.parent
                                            / "references" / "naming-corpus.json"))
    args = ap.parse_args()
    samples = load_corpus(args.corpus)
    if samples is None:
        print("CHECK-ERROR  语料库不存在: %s" % args.corpus)
        return 2
    n = len(samples)
    exact_name, exact_dn = [], []
    prefix_hits, contain_hits, similar = [], [], []
    best = (0.0, "")
    # §10.1.2 近名四档：发音/词干/缩写/大小写，逐样本累积命中
    near_hits = []
    cand = {"name": args.name, "display_zh": args.display_zh,
            "display_en": args.display_en}
    for s in samples:
        nm = (s.get("slug") or "").lower()
        dn = s.get("display_name") or ""
        if nm and nm == args.name.lower():
            exact_name.append(nm)
        if dn and dn == args.display_zh:
            exact_dn.append(dn)
        if nm and family_prefix(nm) and family_prefix(nm) == family_prefix(args.name.lower()) \
                and nm != args.name.lower():
            prefix_hits.append(nm)
        if dn and dn != args.display_zh and (dn in args.display_zh or args.display_zh in dn):
            contain_hits.append(dn)
        if dn and dn != args.display_zh:
            r = difflib.SequenceMatcher(None, args.display_zh, dn).ratio()
            if r > best[0]:
                best = (r, dn)
        # 近名四档（对每个样本比对，跳过精确撞名者避免重复报）
        if nm != args.name.lower() or dn != args.display_zh:
            sample = {"name": s.get("slug") or s.get("dir") or "",
                      "display_zh": dn, "display_en": s.get("display_name_en") or ""}
            for nh in nearname.compare_pair(cand, sample):
                near_hits.append(dict(nh, sample=sample.get("name") or dn))
    if exact_name:
        add("FAIL", "DUP-NAME", "name 与库内样本精确撞名: %s" % ", ".join(exact_name))
    else:
        add("PASS", "DUP-NAME", "name 无精确撞名（对照 %d 样本）" % n)
    if exact_dn:
        add("FAIL", "DUP-DN", "展示名与库内样本精确撞名: %s" % ", ".join(exact_dn))
    else:
        add("PASS", "DUP-DN", "展示名无精确撞名")
    if prefix_hits:
        add("WARN", "DUP-PREFIX", "与样本同 family 前缀（检索可能被同族稀释，属系列化则正常）: %s"
            % ", ".join(prefix_hits[:5]))
    if contain_hits:
        add("WARN", "DUP-CONTAIN", "展示名与样本存在包含关系: %s" % ", ".join(contain_hits[:5]))
    if best[0] >= 0.72:
        add("WARN", "DUP-SIMILAR", "展示名与「%s」相似度 %.2f ≥ 0.72——考虑换关键词或加角色词拉开"
            % (best[1], best[0]))
    else:
        add("PASS", "DUP-SIMILAR", "最高相似度 %.2f < 0.72（%s）" % (best[0], best[1] or "无"))
    # ---- 英文名查重（对照库内 display_name_en 字段，市场候选多数缺失，只对有该字段的样本判定）----
    if args.display_en:
        en_pool = [(s.get("display_name_en") or "") for s in samples]
        en_pool = [x for x in en_pool if x]
        en_exact = [x for x in en_pool if x.lower() == args.display_en.lower()]
        en_best = (0.0, "")
        for x in en_pool:
            if x.lower() == args.display_en.lower():
                continue
            r = difflib.SequenceMatcher(None, args.display_en.lower(), x.lower()).ratio()
            if r > en_best[0]:
                en_best = (r, x)
        if en_exact:
            add("FAIL", "DUP-EN", "英文名与库内样本精确撞名: %s" % ", ".join(en_exact))
        else:
            add("PASS", "DUP-EN", "英文名无精确撞名（对照 %d 个有英文字段的样本）" % len(en_pool))
        if en_best[0] >= 0.72:
            add("WARN", "DUP-EN-SIMILAR", "英文名与「%s」相似度 %.2f ≥ 0.72" % (en_best[1], en_best[0]))
        else:
            add("PASS", "DUP-EN-SIMILAR", "英文最高相似度 %.2f < 0.72" % en_best[0])
    else:
        add("WARN", "DUP-EN", "未提供 --display-en：英文名未查重（双语字段建议必填并查重）")

    # ---- §10.1.2 近名四档（WARN 级线索，不判 FAIL）----
    if near_hits:
        by_code = {}
        for h in near_hits:
            by_code.setdefault(h["code"], []).append(h)
        conflict = nearname.conflict_score(near_hits)
        for code, group in sorted(by_code.items()):
            sample_names = ", ".join(sorted(set(g["sample"] for g in group))[:4])
            label = group[0]["label"]
            add("WARN", "NEAR-" + code, "%s：%s（样本 %s）" % (label, group[0]["detail"], sample_names))
        add("WARN", "NEAR-SCORE", "冲突度 %d/100（四档命中 %d 处）——建议换词或加角色词拉开" %
            (conflict, len(near_hits)))
    else:
        add("PASS", "NEAR-ALL", "近名四档（发音/词干/缩写/大小写）无命中")

    n_fail = sum(1 for lv, _, _ in RESULTS if lv == "FAIL")
    n_warn = sum(1 for lv, _, _ in RESULTS if lv == "WARN")
    for lv, code, msg in RESULTS:
        print("%s  %s  %s" % (lv, code, msg))
    print("== 汇总: FAIL=%d WARN=%d（语料 %d 样本）==" % (n_fail, n_warn, n))
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""corpus_search.py —— 语料快速检索与筛选（纯标准库，零第三方依赖）。

职责：对命名技能的两份内置语料（命名样本库 naming-corpus.json / 容量语料库
capacity-corpus.json）做关键词、品类、档位、密度多维检索；可选指向外部原始
采样件（如注册表 4000 条采样，文件留外部不入包）按关键词查同行。

用法：
  python corpus_search.py --kw 合同                          # 两库都搜
  python corpus_search.py --kw 舆情 --source capacity        # 只搜容量语料
  python corpus_search.py --source naming --category finance --top 5
  python corpus_search.py --kw 舆情 --tier 饱和              # 只看饱和赛道
  python corpus_search.py --kw 爬虫 --raw "C:/…/cpd_sample.json" --top 10   # 查外部原始件同行

退出码：0 = 有命中；1 = 无命中；2 = 用法错 / 语料文件缺失。
输出为行式条目，前缀标来源（NAMING / TRACK / REG / RAW），可直接人读或逐行解析。
"""
import argparse
import json
import sys
from pathlib import Path

REFS = Path(__file__).resolve().parent.parent / "references"
NAMING = REFS / "naming-corpus.json"
CAPACITY = REFS / "capacity-corpus.json"


def load(path):
    """职责：读 JSON 文件。返回：dict 或 None（缺失/坏文件不抛，交调用方判级）。"""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def match(text, kw):
    """职责：大小写不敏感子串匹配。返回：bool。"""
    return bool(text) and kw.lower() in str(text).lower()


def search_naming(kw, category, top):
    """职责：命名样本库检索。返回：行列表。"""
    data = load(NAMING) or {}
    rows = []
    for s in data.get("samples", []):
        if category and (s.get("category") or "").lower() != category.lower():
            continue
        blob = " ".join(str(s.get(k, "")) for k in
                        ("slug", "display_name", "display_name_en", "desc_zh", "description"))
        if kw and not match(blob, kw):
            continue
        desc = (s.get("desc_zh") or s.get("description") or "")[:40]
        rows.append("NAMING  %-28s | %s | %s | %s" %
                    (s.get("slug") or s.get("dir") or "?", s.get("display_name") or "?",
                     s.get("category") or "-", desc))
    return rows[:top] if top else rows


def search_capacity(kw, tier, top):
    """职责：容量语料检索（赛道 + 注册表品类）。返回：行列表。"""
    data = load(CAPACITY) or {}
    rows = []
    for t in data.get("wb_tracks", []):
        blob = "%s %s %s" % (t.get("track"), t.get("top_word"),
                             " ".join(t.get("exemplars") or []))
        if kw and not match(blob, kw):
            continue
        if tier and t.get("tier") != tier:
            continue
        rows.append("TRACK   %-8s %-8s 候选%d家 撞词=%s %.0f%%" %
                    (t.get("tier"), t.get("track"), t.get("candidate_count"),
                     t.get("top_word") or "无", (t.get("top_word_coverage") or 0) * 100))
    reg = data.get("registry", {})
    for cat, r in sorted(reg.items(), key=lambda kv: -kv[1].get("sample_count", 0)):
        blob = "%s %s" % (cat, r.get("top_word"))
        if kw and not match(blob, kw):
            continue
        rows.append("REG     %-16s 采样%4d 密度%.1f%% 行业撞词=%s 热头部下载=%s" %
                    (cat, r.get("sample_count", 0), r.get("density_pct", 0),
                     r.get("top_word") or "无", r.get("hot_downloads", "-")))
    return rows[:top] if top else rows


def search_raw(raw_path, kw, top):
    """职责：外部原始采样件检索（查同行；文件不入包）。返回：行列表或错误行。"""
    data = load(raw_path)
    if data is None:
        return ["RAW-ERR 无法读取外部采样件：%s（如实报缺，不猜）" % raw_path], True
    if not isinstance(data, list):
        return ["RAW-ERR 采样件应为数组，实得 %s" % type(data).__name__], True
    rows, err = [], False
    for p in data:
        blob = "%s %s" % (p.get("name"), p.get("description"))
        if kw and not match(blob, kw):
            continue
        rows.append("RAW     %-32s cat=%-12s dl=%s" %
                    (p.get("name") or "?", p.get("category") or "-",
                     p.get("downloads") if p.get("downloads") is not None else "-"))
    rows = rows[:top] if top else rows
    return rows, False


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--kw", help="关键词（大小写不敏感子串，作用名字/描述/赛道/撞词）")
    ap.add_argument("--source", choices=["naming", "capacity", "both"], default="both")
    ap.add_argument("--category", help="命名样本按品类筛选（如 finance / coding）")
    ap.add_argument("--tier", choices=["饱和", "中度", "蓝海"], help="容量赛道按档位筛选")
    ap.add_argument("--top", type=int, default=10, help="每来源最多输出条数（默认 10）")
    ap.add_argument("--raw", help="外部原始采样件路径（可选，文件不入包）")
    args = ap.parse_args()

    if not args.kw and not args.category and not args.tier and not args.raw:
        print("用法错：至少给 --kw / --category / --tier / --raw 之一")
        return 2
    if args.source in ("naming", "both") and args.category and not NAMING.is_file():
        print("FAIL  [CS-NAMING] 命名样本库缺失：%s" % NAMING)
        return 2
    if args.source in ("capacity", "both") and not CAPACITY.is_file():
        print("FAIL  [CS-CAP] 容量语料缺失：%s" % CAPACITY)
        return 2

    rows, hard_err = [], False
    if args.source in ("naming", "both"):
        rows += search_naming(args.kw, args.category, args.top)
    if args.source in ("capacity", "both"):
        rows += search_capacity(args.kw, args.tier, args.top)
    if args.raw:
        raw_rows, err = search_raw(args.raw, args.kw, args.top)
        rows += raw_rows
        hard_err = hard_err or err

    for line in rows:
        print(line)
    print("== 命中 %d 条 ==" % len(rows))
    if hard_err:
        return 2
    return 0 if rows else 1


if __name__ == "__main__":
    sys.exit(main())

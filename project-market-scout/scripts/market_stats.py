# -*- coding: utf-8 -*-
"""market_stats.py — 赛道竞品统计与饱和档判定（纯标准库，确定性）。

输入竞品名单（逗号分隔或 JSON 文件），对指定赛道词做撞词统计，
按可调阈值判 饱和/中度/蓝海 三档，输出统计层 JSON。

用法:
  python market_stats.py --track "赛道词" --competitors "名1,名2,名3" [--out stats.json] [--strict]
  python market_stats.py --track "赛道词" --competitors-file comp.json [--out stats.json]

退出码: 0 正常 / 1 --strict 下饱和赛道撞核心词 / 2 用法错或竞品不足
"""
import argparse, json, os, re, sys, datetime

SAT_DEFAULT_COUNT = 5   # 饱和档竞品数下限（商业市场口径，独立于技能资产口径）
SAT_DEFAULT_COV = 0.60  # 饱和档撞词率下限
MID_DEFAULT_COUNT = 3   # 中度档竞品数下限
BLUE_MAX_COV = 0.20     # 撞词率低于此线 = 大词无人占 = 蓝海（挂源口径：零撞词判蓝海）
MIN_COMPETITORS = 3     # 低于此数 = 样本过薄


def ngram2(word):
    """中文复合词拆 2-gram；ASCII 词按整体与单词拆。"""
    word = word.strip()
    if not word:
        return []
    grams = [word]
    if re.search(r'[\u4e00-\u9fff]', word) and len(word) >= 2:
        grams += [word[i:i + 2] for i in range(len(word) - 1)]
    else:
        grams += [t for t in re.split(r'[\s\-_]+', word.lower()) if t]
    return sorted(set(grams))


def stats_for(track, competitors, sat_count, sat_cov, mid_count):
    grams = ngram2(track)
    hits = {}
    for g in grams:
        g_low = g.lower()
        cnt = sum(1 for c in competitors if g_low in c.lower())
        if cnt:
            hits[g] = cnt
    n = len(competitors)
    if hits:
        top_word = max(hits.items(), key=lambda kv: (kv[1], len(kv[0])))[0]
        coverage = hits[top_word] / n if n else 0.0
    else:
        top_word, coverage = "", 0.0
    if n >= sat_count and coverage >= sat_cov:
        tier = "饱和"          # 家多且撞词率高：大词被占死
    elif coverage < BLUE_MAX_COV or n < mid_count:
        tier = "蓝海"          # 大词没人占（无论家数）或竞品太少
    else:
        tier = "中度"          # 家数够、撞词率中等：可带前缀+区分维度
    return {
        "track": track,
        "competitor_count": n,
        "top_word": top_word,
        "top_word_coverage": round(coverage, 4),
        "tier": tier,
        "_meta": {
            "schema": "market-stats/1",
            "built": datetime.date.today().isoformat(),
            "thresholds": {"sat_min_count": sat_count, "sat_min_cov": sat_cov,
                           "mid_min_count": mid_count, "blue_max_cov": BLUE_MAX_COV,
                           "thin_below": MIN_COMPETITORS},
            "note": "统计层产物；档位为决策参考非判决；样本<%d 家时置信度低" % MIN_COMPETITORS,
        },
    }


def load_competitors(args):
    if args.competitors_file:
        raw = open(args.competitors_file, encoding="utf-8").read()
        data = json.loads(raw)
        if isinstance(data, dict):
            data = data.get("competitors") or data.get("candidates") or []
        return [str(x).strip() for x in data if str(x).strip()]
    if args.competitors:
        return [x.strip() for x in args.competitors.split(",") if x.strip()]
    return []


def main():
    ap = argparse.ArgumentParser(description="赛道竞品统计与饱和档判定")
    ap.add_argument("--track", required=True, help="赛道词（如 外卖代运营）")
    ap.add_argument("--competitors", help="逗号分隔竞品名")
    ap.add_argument("--competitors-file", help="JSON 文件（list 或 {competitors:[...]})")
    ap.add_argument("--out", help="统计 JSON 落盘路径（缺省只打印）")
    ap.add_argument("--sat-count", type=int, default=SAT_DEFAULT_COUNT)
    ap.add_argument("--sat-cov", type=float, default=SAT_DEFAULT_COV)
    ap.add_argument("--mid-count", type=int, default=MID_DEFAULT_COUNT)
    ap.add_argument("--strict", action="store_true",
                    help="处于饱和档且撞中核心词时以非零退出（供自动化闸门）")
    args = ap.parse_args()

    comps = load_competitors(args)
    if not args.track.strip():
        print("FAIL [USAGE] --track 不能为空")
        return 2
    if len(comps) < MIN_COMPETITORS:
        print("FAIL [THIN] 竞品仅 %d 家（<%d），样本过薄——补采证或如实降级，不判档"
              % (len(comps), MIN_COMPETITORS))
        return 2

    result = stats_for(args.track, comps, args.sat_count, args.sat_cov, args.mid_count)
    out = json.dumps(result, ensure_ascii=False, indent=2)
    print(out)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(out)
    if args.strict and result["tier"] == "饱和" and result["top_word_coverage"] >= args.sat_cov:
        print("FAIL [STRICT-SAT] 饱和赛道撞核心词 %s（%.0f%%）——按差异化策略起名"
              % (result["top_word"], result["top_word_coverage"] * 100))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

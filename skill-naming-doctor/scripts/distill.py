# -*- coding: utf-8 -*-
"""distill.py —— 市场信号蒸馏器（纯标准库，零第三方依赖）。

职责：把市场扫描的原始样本（可能几千条）蒸馏成**统计层**语料——每个赛道只留
候选数 / 核心撞词 / 撞词率 / 饱和档位 / 命名策略，外加注册表品类密度统计。
原始样本**永不入包**：留在外部工作区，包体积只随统计层小幅变化（默认预算 10KB）。

用法：
  python distill.py --wb-scan scan.json --out corpus.json \
      [--registry-sample sample.json] [--budget-kb 10] [--note "来源备注"]

输入格式（JSON）：
  wb-scan:       [{"track": "...", "query": "...", "candidates": ["名", ...]}, ...]
  registry-sample: [{"name": "...", "category": "...", "downloads": 123}, ...]

退出码：0 = 蒸馏成功、治理校验通过且在预算内；1 = 产物超体积预算（文件已写，需人工瘦身）；
2 = 用法错 / 输入文件缺失 / 结构不符；3 = 蒸馏产物未过治理校验（schema/一致性/新鲜度）。
也可对既有语料单独治理体检：--validate-corpus <path>。
"""
import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

STOP_WORDS = {"助手", "工具", "生成器", "管理", "学习", "设计", "分析", "系统"}
# 判级阈值常量（错序排列；扁平写进产物 _meta 供消费技能按字段读取）
SAT_MIN_COV = 0.6
MID_MIN_COUNT = 2
SAT_MIN_COUNT = 4
SCHEMA_MAJOR = 1  # 产物 schema 主版本；完整标识运行时拼装，改版升这里
SCHEMA_ID = "capacity-corpus/%d" % SCHEMA_MAJOR
TTL_DAYS = 14
TIERS = {"饱和", "中度", "蓝海"}


def tier_of(count, cov):
    """职责：判饱和档位。返回：档位名。阈值取上方三常量。
    策略话术不在此产出一律由消费端判定器负责——语料只存数据，不存建议。"""
    if count >= SAT_MIN_COUNT and cov >= SAT_MIN_COV:
        return "饱和"
    if count >= MID_MIN_COUNT:
        return "中度"
    return "蓝海"


def split_names(names, track):
    """职责：收集候选词集（名字拆段 + 赛道名拆词）。返回：候选词集合。"""
    cands = set()
    for n in names:
        for w in re.split(r"[·|｜/／—\-–\s（）()：:]+", n):
            w = w.strip()
            if len(w) >= 2 and w not in STOP_WORDS and not w.isdigit():
                cands.add(w)
    cands |= set(re.findall(r"[A-Za-z0-9]+", track))
    s = track
    for i in range(len(s) - 1):
        cands.add(s[i:i + 2])
    return cands


def collision(names, track):
    """职责：算赛道内展示名的高频撞词（含嵌在复合词里的核心词，大小写不敏感）。
    返回：(top词, 覆盖率, 高频词表)。"""
    low = [n.lower() for n in names]
    hits = []
    for w in split_names(names, track):
        wl = w.lower()
        if wl in STOP_WORDS or wl == track.lower():
            continue
        c = sum(1 for n in low if wl in n)
        if c >= 2:
            hits.append((w, c))
    # 覆盖率优先，同覆盖率取更长词（更具体）
    hits.sort(key=lambda x: (-x[1] / len(names), -len(x[0])))
    if not hits:
        return None, 0.0, []
    top, c = hits[0]
    return top, c / len(names), [(w, n) for w, n in hits[:5]]


def validate_corpus(corpus):
    """职责：治理校验——schema 完整性、档位与阈值一致性、数值范围、重复赛道。
    返回：问题清单（空 = 通过）。这是数据治理的硬闸，生产即检验。"""
    problems = []
    meta = corpus.get("_meta") or {}
    if meta.get("schema") != SCHEMA_ID:
        problems.append("GOV-SCHEMA 缺失或不符 schema 标识（期望 %s）" % SCHEMA_ID)
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(meta.get("built", ""))):
        problems.append("GOV-BUILT built 不是 YYYY-MM-DD")
    if not meta.get("sources"):
        problems.append("GOV-SRC 没有来源留痕（sources 为空）")
    tracks = corpus.get("wb_tracks") or []
    if not tracks:
        problems.append("GOV-EMPTY wb_tracks 为空")
    seen = set()
    for t in tracks:
        tid = t.get("track") or ""
        if tid in seen:
            problems.append("GOV-DUP 赛道重复：%s" % tid)
        seen.add(tid)
        if (t.get("candidate_count") or 0) < 2:
            problems.append("GOV-COUNT 赛道 %s 候选数 <2" % tid)
        cov = t.get("top_word_coverage")
        if cov is None or not (0 <= cov <= 1):
            problems.append("GOV-COV 赛道 %s 撞词率越界 [0,1]：%r" % (tid, cov))
        if t.get("tier") not in TIERS:
            problems.append("GOV-TIER 赛道 %s 档位非法：%r" % (tid, t.get("tier")))
        else:
            # 档位必须与阈值重算一致（防人工改数）
            expect = tier_of(t.get("candidate_count") or 0, cov or 0)
            if t.get("tier") != expect:
                problems.append("GOV-CONSIST 赛道 %s 档位 %s 与阈值重算 %s 不符"
                                % (tid, t["tier"], expect))
        ex = t.get("exemplars") or []
        if not ex or len(ex) > 2:
            problems.append("GOV-EXEMPLAR 赛道 %s 示范名须 1-2 条，实得 %d" % (tid, len(ex)))
    for cat, r in (corpus.get("registry") or {}).items():
        d = r.get("density_pct")
        if d is None or not (0 < d <= 100):
            problems.append("GOV-DENSITY 品类 %s 密度越界 (0,100]：%r" % (cat, d))
        if (r.get("sample_count") or 0) < 15:
            problems.append("GOV-SAMPLE 品类 %s 采样数 <15 不该入库" % cat)
    return problems


def distill_registry(sample):
    """职责：注册表采样 → 品类密度统计。返回：dict[品类 → 统计]。"""
    cats = Counter(p.get("category") or "(未分类)" for p in sample)
    out = {}
    for c, n in cats.most_common():
        if c == "(未分类)" or n < 15:
            continue
        names = [p.get("name", "") for p in sample
                 if (p.get("category") or "") == c and p.get("name")]
        top, cov, _ = collision(names, c)
        dls = [p.get("downloads") or 0 for p in sample
               if (p.get("category") or "") == c]
        out[c] = {"sample_count": n, "density_pct": round(100 * n / len(sample), 1),
                  "top_word": top, "top_word_coverage": round(cov, 2),
                  "hot_downloads": max(dls)}
    return out


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--wb-scan", help="赛道扫描原始件（JSON，原始件不入包）")
    ap.add_argument("--registry-sample", help="注册表采样原始件（JSON，可选）")
    ap.add_argument("--out", help="蒸馏产物路径（消费技能的语料文件）")
    ap.add_argument("--budget-kb", type=int, default=10, help="产物体积预算 KB（默认 10）")
    ap.add_argument("--note", default="", help="来源备注写进 _meta.sources")
    ap.add_argument("--validate-corpus", dest="validate_corpus",
                    help="只对既有语料做治理体检（schema/一致性/新鲜度字段），不蒸馏")
    args = ap.parse_args()

    # 纯治理体检模式
    if args.validate_corpus:
        vp = Path(args.validate_corpus)
        if not vp.is_file():
            print("FAIL  [GOV-INPUT] 语料不存在：%s" % vp)
            return 2
        try:
            corpus = json.loads(vp.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            print("FAIL  [GOV-INPUT] 语料不可解析：%s" % exc)
            return 2
        problems = validate_corpus(corpus)
        if problems:
            for p in problems:
                print("FAIL  %s" % p)
            print("== 治理校验 FAIL（%d 项）==" % len(problems))
            return 3
        print("== 治理校验 PASS（schema=%s built=%s）=="
              % (corpus.get("_meta", {}).get("schema"), corpus.get("_meta", {}).get("built")))
        return 0

    if not args.wb_scan or not args.out:
        print("用法错：蒸馏须给 --wb-scan + --out；只做治理体检给 --validate-corpus <path>")
        return 2

    scan_path = Path(args.wb_scan)
    if not scan_path.is_file():
        print("FAIL  [DIST-INPUT] 扫描原始件不存在：%s" % scan_path)
        return 2
    try:
        tracks = json.loads(scan_path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        print("FAIL  [DIST-INPUT] 扫描件不可解析：%s" % exc)
        return 2
    if not isinstance(tracks, list) or not tracks:
        print("FAIL  [DIST-INPUT] 扫描件应为非空数组 [{track, candidates:[...]}]")
        return 2

    wb = []
    for t in tracks:
        names = t.get("candidates") or []
        track = t.get("track") or ""
        if not track or len(names) < 2:
            print("FAIL  [DIST-INPUT] 赛道「%s」缺 track 或 candidates 少于 2 条" % track)
            return 2
        top, cov, hits = collision(names, track)
        tier = tier_of(len(names), cov)
        wb.append({"track": track, "candidate_count": len(names),
                   "top_word": top, "top_word_coverage": round(cov, 2),
                   "exemplars": names[:2],  # 只留 2 个示范名，全名单不进包
                   "tier": tier})

    registry = {}
    srcs = ["wb-scan: %s（%d 赛道，原始件留外部不入包）" % (scan_path.name, len(tracks))]
    if args.registry_sample:
        rsp = Path(args.registry_sample)
        if not rsp.is_file():
            print("FAIL  [DIST-INPUT] 注册表采样件不存在：%s" % rsp)
            return 2
        sample = json.loads(rsp.read_text(encoding="utf-8"))
        registry = distill_registry(sample)
        srcs.append("registry-sample: %s（%d 条采样，原始件留外部不入包）" % (rsp.name, len(sample)))
    if args.note:
        srcs.append(args.note)

    corpus = {
        "_meta": {
            "schema": SCHEMA_ID,
            "built": time.strftime("%Y-%m-%d"),
            "ttl_days": TTL_DAYS,
            "sources": srcs,
            "sat_min_count": SAT_MIN_COUNT,
            "sat_min_cov": SAT_MIN_COV,
            "mid_min_count": MID_MIN_COUNT,
        },
        "registry": registry,
        "wb_tracks": wb,
    }
    text = json.dumps(corpus, ensure_ascii=False, indent=1)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")

    kb = len(text.encode("utf-8")) / 1024.0
    print("DISTILLED %d 赛道 + %d 注册表品类 → %s（%.1f KB / 预算 %d KB）"
          % (len(wb), len(registry), out_path, kb, args.budget_kb))
    if kb > args.budget_kb:
        print("FAIL  [DIST-BUDGET] 超体积预算——检查是否把原始样本/全候选名单带进了统计层")
        return 1
    # 生产即检验：治理校验不过就不算蒸馏完成
    problems = validate_corpus(corpus)
    if problems:
        for p in problems:
            print("FAIL  %s" % p)
        print("== 治理校验 FAIL（%d 项）——产物已写但不得回灌消费技能 ==" % len(problems))
        return 3
    print("GOV    治理校验 PASS（schema=%s ttl=%d 天）" % (SCHEMA_ID, TTL_DAYS))
    for w in wb:
        print("  %-8s %s  top=%s %.0f%%" % (w["track"], w["tier"],
              w["top_word"] or "无", w["top_word_coverage"] * 100))
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""capacity_check.py —— 赛道容量判定与命名策略（纯标准库，零第三方依赖）。

职责：起名第 0 步——先判赛道容量，再定命名策略。数据源是蒸馏进包的
capacity-corpus.json（注册表采样 4000 条 + 本市场 12 赛道扫描的统计层），
原始样本不进包。语料没有的赛道如实报缺，指路现场扫描，不猜。

用法：
  python capacity_check.py --track "合同"            # 查赛道容量与策略
  python capacity_check.py --track "合同" --name "合同智能审核助手"
          [--strict]                                  # 饱和赛道撞大词 → 退出 1
          [--registry-cat productivity]               # 附行业注册表密度

退出码：0 = 报告正常输出；1 = --strict 下饱和赛道撞核心大词；2 = 用法错/语料缺赛道。
判级阈值扁平存于语料 `_meta`（蒸馏器写入），本脚本按语料现成档位判定并映射策略话术，
消费端守卫：schema 前缀校验 + TTL 过期告警。
"""
import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

CORPUS = Path(__file__).resolve().parent.parent / "references" / "capacity-corpus.json"
SCHEMA_PREFIX = "capacity-corpus/"


def load_corpus(path):
    """职责：读语料并做消费端治理守卫。返回：(corpus 或 None, 退出码, 输出行)。"""
    p = Path(path)
    if not p.is_file():
        return None, 2, ["FAIL  [CAP-CORPUS] 语料缺失：%s" % p.name]
    try:
        corpus = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # 坏文件/不可读都按缺料处理，不猜
        return None, 2, ["FAIL  [CAP-CORPUS] 语料不可解析：%s" % exc]
    meta = corpus.get("_meta") or {}
    schema = str(meta.get("schema") or "")
    if not schema.startswith(SCHEMA_PREFIX):
        return None, 2, ["FAIL  [CAP-SCHEMA] 语料 schema=%r 与消费端期望前缀 %s* 不符——"
                         "先更新蒸馏器与消费者两侧再回灌" % (schema, SCHEMA_PREFIX)]
    lines = []
    built = str(meta.get("built") or "")
    ttl = meta.get("ttl_days")
    try:
        b = time.strptime(built, "%Y-%m-%d")
        age = (date.today() - date(b.tm_year, b.tm_mon, b.tm_mday)).days
    except ValueError:
        age = None
    if age is None or not ttl or age > ttl:
        lines.append("WARN   [CAP-STALE] 语料 built=%s 已 %s 天未更新（TTL=%s 天，缺失同判过期）"
                     "——容量信号会漂移，按本技能「语料维护」章节重蒸馏后再起名"
                     % (built or "缺失", "未知" if age is None else age, ttl))
    return corpus, 0, lines


def find_track(corpus, query):
    """职责：按关键词匹配赛道。返回：赛道条目或 None。匹配口径：子串双向 + 二字滑窗重叠。"""
    q = query.lower()
    for t in corpus.get("wb_tracks", []):
        name = t["track"].lower()
        if q in name or name in q:
            return t
    qgrams = {q[i:i + 2] for i in range(len(q) - 1)}
    best, score = None, 0
    for t in corpus.get("wb_tracks", []):
        name = t["track"].lower()
        grams = {name[i:i + 2] for i in range(len(name) - 1)}
        ov = len(qgrams & grams)
        if ov > score:
            best, score = t, ov
    return best if score >= 1 else None


def main():
    # 档位 → 命名策略（策略话术归消费端；语料只存数据，蒸馏器不产建议）
    STRATEGY = {
        "饱和": "禁用赛道大词直占；用差异化机制词/场景词/角色词拉开（可看语料 exemplars 示范名）",
        "中度": "大词可带前缀；加一个区分维度（对象/机制/场景）",
        "蓝海": "大词直占，先占位再细化",
    }
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--track", help="赛道关键词（如：合同 / PPT / 清洗）")
    ap.add_argument("--name", help="候选展示名（可选，做撞大词检查）")
    ap.add_argument("--registry-cat", dest="registry_cat", help="注册表品类英文 id（可选）")
    ap.add_argument("--corpus", help="语料路径覆盖（默认用包内内置语料；测试可指 fixtures）")
    ap.add_argument("--strict", action="store_true", help="饱和赛道撞核心大词时退出 1")
    args = ap.parse_args()

    if not args.track:
        print("用法错：必须给 --track（python capacity_check.py --track 合同 --name 候选名）")
        return 2
    corpus, guard_code, guard_lines = load_corpus(args.corpus or CORPUS)
    for line in guard_lines:
        print(line)
    if corpus is None:
        return guard_code

    t = find_track(corpus, args.track)
    if t is None:
        print("MISS  [CAP-TRACK] 语料库无「%s」赛道记录——用市场搜索现扫 5 家候选，"
              "再按本技能「语料维护」章节蒸馏回灌（原始样本不入包，包体积不变）" % args.track)
        return 2

    cov = t["top_word_coverage"]
    print("TIER   %s   （赛道「%s」候选 %d 家，核心撞词「%s」覆盖率 %.0f%%）"
          % (t["tier"], t["track"], t["candidate_count"], t.get("top_word") or "无", cov * 100))
    print("ADVICE %s" % STRATEGY.get(t["tier"], "（未知档位 %s——语料 schema 可能变了，先查蒸馏器）" % t["tier"]))
    for w in t.get("exemplars", []):
        print("EXEMPLAR %s" % w)

    reg = corpus.get("registry", {}).get(args.registry_cat) if args.registry_cat else None
    if args.registry_cat and not reg:
        print("MISS   [CAP-REG] 注册表无品类「%s」统计（有：%s）"
              % (args.registry_cat, "、".join(sorted(corpus.get("registry", {}))[:8])))
    elif reg:
        print("REG    %s 采样 %d 条 / 密度 %.1f%% / 热头部下载 %s / 行业撞词「%s」%.0f%%"
              % (args.registry_cat, reg["sample_count"], reg["density_pct"],
                 reg["hot_downloads"], reg.get("top_word") or "无", (reg.get("top_word_coverage") or 0) * 100))

    code = 0
    if args.name:
        low = args.name.lower()
        top = (t.get("top_word") or "").lower()
        if t["tier"] == "饱和" and top and top in low:
            print("WARN   [CAP-COLLIDE] 候选名撞饱和赛道核心大词「%s」——大词已被 %.0f%% 同行占用，"
                  "换机制词/场景词/角色词拉开（可对照上方 EXEMPLAR 的差异化思路）" % (t["top_word"], cov * 100))
            code = 1 if args.strict else 0
        elif top and top in low:
            print("WARN   [CAP-COLLIDE] 候选名含赛道常用词「%s」——中度赛道可带前缀区分，或加机制/场景词" % t["top_word"])
        else:
            print("PASS   [CAP-NAME] 候选名未撞「%s」赛道核心大词" % t["track"])
    return code


if __name__ == "__main__":
    sys.exit(main())

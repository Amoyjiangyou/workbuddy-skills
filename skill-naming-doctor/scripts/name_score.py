#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""name_score.py —— 命名六维评分器（纯标准库，零第三方依赖）。

判据来源：智能体技能自进化与命名简介总报告 §7.3「命名评分维度」——
贴合度 / 可发现性 / 可读性 / 冲突度 / 长度 / 一致性，六维逐项打分（0-100），
综合分取加权平均，并给出短板维度与改进建议。

定位：与 name_check.py（硬红线 PASS/FAIL）互补——check 判"能不能用"，
score 判"好不好"。争名时按分数选最优候选；分数不替代红线（FAIL 的名字
即使分数高也不得采用）。

用法：
  python name_score.py --name my-audit --display-zh "我的审计师" \
      --display-en "My Auditor" [--desc "简介文本"] [--corpus references/naming-corpus.json] \
      [--json out.json]

评分口径（每维 0-100，权重见 WEIGHTS）：
  D1 贴合度   名实是否相符：name/display 的核心词与 --desc 描述的能力是否对得上
  D2 可发现性 核心检索词是否落在 name/display 里（用户会说的词）
  D3 可读性   好念好记好引用：长度适中、无生僻拼接、kebab-case 清晰
  D4 冲突度   对照语料库近名四档 + 精确撞名命中程度（越不冲突分越高）
  D5 长度     name ≤64、中文展示名 ≤15、英文展示名 ≤60，超长扣分
  D6 一致性   与 family 前缀、Meta 前缀（using-/skill-forge-）、目录=kebab 的符合度

退出码：0 = 出分成功（无论高低）；1 = 精确撞名（冲突度为 0 且判 FAIL）；2 = 用法错。
"""
import argparse
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nearname  # noqa: E402

WEIGHTS = {"D1-贴合度": 0.25, "D2-可发现性": 0.20, "D3-可读性": 0.15,
           "D4-冲突度": 0.20, "D5-长度": 0.10, "D6-一致性": 0.10}
NAME_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")

# 通用能力词根（用于贴合度：desc 里出现的能力词 vs 名字里的词根是否同源）
ABILITY_WORDS = {
    "audit": ("审计", "校验", "核对", "审查"), "clean": ("清理", "瘦身", "扫描", "回收"),
    "check": ("检查", "校验", "体检", "审计"), "generate": ("生成", "产出", "创建"),
    "search": ("检索", "搜索", "查询", "查重"), "score": ("评分", "打分", "判级", "评分"),
    "build": ("构建", "生成", "搭建"), "guard": ("守卫", "防护", "拦截", "护栏"),
    "name": ("命名", "起名", "名字"), "desc": ("简介", "描述", "说明"),
    "test": ("测试", "回归", "压测"), "distill": ("蒸馏", "提炼", "回灌"),
    "extract": ("提取", "抽取", "解析"), "convert": ("转换", "压缩", "格式化"),
    "design": ("设计", "绘制"), "write": ("撰写", "写作", "写稿"),
}


def _load_samples(path):
    p = Path(path)
    if not p.is_file():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("samples", [])
    except (ValueError, OSError):
        return []


def _tokens(name):
    return [t for t in (name or "").lower().split("-") if t]


def score_fit(name, display_zh, desc):
    """D1 贴合度：desc 里的能力词根与 name/display 是否同源。返回：(分, 说明)。"""
    if not desc:
        return 60, "未提供 --desc：贴合度按中性 60 计（补全简介后可精确评分）"
    hits = []
    for root, zh_words in ABILITY_WORDS.items():
        in_name = root in _tokens(name) or root in name.lower()
        in_desc = any(w in desc for w in zh_words)
        if in_name and in_desc:
            hits.append(root)
        # 中文展示名命中能力词
        if in_desc and any(w in display_zh for w in zh_words):
            hits.append(root)
    if hits:
        return min(100, 80 + 10 * len(set(hits))), "能力词根对得上：%s" % ", ".join(sorted(set(hits)))
    return 45, "名字词根与简介能力词无交集：疑似名实不符（报告 §10.1.3）"


def score_discover(name, display_zh, desc):
    """D2 可发现性：核心检索词是否落在 name/display。返回：(分, 说明)。"""
    if not desc:
        return 60, "未提供 --desc：可发现性按中性 60 计"
    # 从 desc 抽中文高频 2-4 字词（取出现≥2次的），看是否进 name/display
    found = []
    for root, zh_words in ABILITY_WORDS.items():
        hot = [w for w in zh_words if desc.count(w) >= 2]
        if not hot:
            continue
        blob = (name + " " + display_zh).lower()
        if any(w.lower() in blob or root in blob for w in hot):
            found.append(hot[0])
    if found:
        return min(100, 85 + 5 * len(found)), "核心检索词已落名：%s" % ", ".join(found[:4])
    return 55, "简介里的高频检索词未落进 name/display：用户可能搜不到"


def score_readable(name, display_zh):
    """D3 可读性：好念好记好引用。返回：(分, 说明)。"""
    notes, sc = [], 100
    seg = _tokens(name)
    if len(seg) >= 5:
        sc -= 20
        notes.append("name 段数 %d 偏多" % len(seg))
    if any(len(s) == 1 for s in seg):
        sc -= 10
        notes.append("含单字母段，不利于引用")
    if display_zh and len(display_zh) > 12:
        sc -= 15
        notes.append("中文展示名 %d 字偏长" % len(display_zh))
    if "·" in display_zh or "—" in display_zh:
        sc -= 5
        notes.append("展示名含分隔符（角色隐喻式，记忆点强但检索略散）")
    return max(0, sc), "；".join(notes) if notes else "长度与分段清晰，好念好记"


def score_conflict(name, display_zh, display_en, samples):
    """D4 冲突度：精确撞名 + 近名四档。返回：(分, 命中明细, 是否精确撞名)。"""
    hits_all, exact = [], False
    cand = {"name": name, "display_zh": display_zh, "display_en": display_en}
    for s in samples:
        sample = {"name": s.get("slug") or s.get("dir") or "",
                  "display_zh": s.get("display_name") or "",
                  "display_en": s.get("display_name_en") or ""}
        if sample["name"] and sample["name"].lower() == name.lower():
            exact = True
            hits_all.append({"code": "EXACT", "detail": "name=%s" % sample["name"]})
        if sample["display_zh"] and sample["display_zh"] == display_zh:
            exact = True
            hits_all.append({"code": "EXACT-DN", "detail": "展示名=%s" % sample["display_zh"]})
        hits_all += nearname.compare_pair(cand, sample)
    if exact:
        return 0, hits_all, True
    if not hits_all:
        return 100, [], False
    # 取最高冲突度折算为"不冲突得分"：冲突度越高分越低
    mx = nearname.conflict_score(hits_all)
    return max(0, 100 - mx), hits_all, False


def score_length(name, display_zh, display_en):
    """D5 长度：三字段按硬阈值评分。返回：(分, 说明)。"""
    sc, notes = 100, []
    if not name or not NAME_RE.match(name):
        sc -= 40
        notes.append("name 格式不合规（不符 kebab-case）")
    elif len(name) > 64:
        sc -= 30
        notes.append("name %d 字符 >64" % len(name))
    if display_zh and len(display_zh) > 15:
        sc -= 30
        notes.append("中文展示名 %d 字 >15（付费资产硬红线）" % len(display_zh))
    if display_en and len(display_en) > 60:
        sc -= 20
        notes.append("英文展示名 %d 字符 >60" % len(display_en))
    return max(0, sc), "；".join(notes) if notes else "三字段长度均在合规区"


def score_consistency(name, family):
    """D6 一致性：family 前缀 + Meta 前缀模式。返回：(分, 说明)。"""
    sc, notes = 100, []
    if name.startswith("using-") or name.startswith("skill-forge-"):
        notes.append("符合元技能/创建器前缀模式（报告 §7.2）")
    if family:
        fam = [x.strip() for x in family.split(",") if x.strip()]
        pre = set(x.split("-")[0] for x in fam)
        if len(pre) > 1:
            sc -= 40
            notes.append("族内前缀不一：%s" % sorted(pre))
        elif name and name.split("-")[0] not in pre and name not in fam:
            sc -= 20
            notes.append("本名前缀与族不一致")
    return max(0, sc), "；".join(notes) if notes else "命名模式一致"


def main():
    ap = argparse.ArgumentParser(description="命名六维评分器（判好坏，不替代红线）")
    ap.add_argument("--name", required=True)
    ap.add_argument("--display-zh", default="")
    ap.add_argument("--display-en", default="")
    ap.add_argument("--desc", default="", help="简介文本（贴合度/可发现性输入）")
    ap.add_argument("--family", default="", help="同族名单，逗号分隔")
    ap.add_argument("--corpus", default=str(Path(__file__).resolve().parent.parent
                                            / "references" / "naming-corpus.json"))
    ap.add_argument("--json", dest="json_out", default="")
    args = ap.parse_args()

    samples = _load_samples(args.corpus)
    dims = {}
    dims["D1-贴合度"] = score_fit(args.name, args.display_zh, args.desc)
    dims["D2-可发现性"] = score_discover(args.name, args.display_zh, args.desc)
    dims["D3-可读性"] = score_readable(args.name, args.display_zh)
    c_score, c_hits, exact = score_conflict(args.name, args.display_zh, args.display_en, samples)
    dims["D4-冲突度"] = (c_score, ("精确撞名，禁止采用" if exact else
                                 ("近名命中 %d 处：%s" % (len(c_hits),
                                  ", ".join(h["code"] for h in c_hits[:6])) if c_hits
                                  else "语料库无近名（对照 %d 样本）" % len(samples))))
    dims["D5-长度"] = score_length(args.name, args.display_zh, args.display_en)
    dims["D6-一致性"] = score_consistency(args.name, args.family)

    total = sum(dims[k][0] * w for k, w in WEIGHTS.items())
    grade = "A" if total >= 85 else "B" if total >= 70 else "C" if total >= 55 else "D"
    weakest = min(dims.items(), key=lambda kv: kv[1][0])

    print("== 命名六维评分（报告 §7.3）==")
    for k, (sc, note) in dims.items():
        print("%-12s %3d  %s" % (k, sc, note))
    print()
    print("综合分 %.1f / 100   等级 %s   短板：%s(%d)" % (total, grade, weakest[0], weakest[1][0]))
    if exact:
        print("FAIL 精确撞名：分数仅供参考，必须换名（name_check.py 判 FAIL）")

    if args.json_out:
        payload = {
            "name": args.name,
            "total": round(total, 1), "grade": grade, "weakest": weakest[0],
            "dimensions": {k: {"score": v[0], "note": v[1], "weight": WEIGHTS[k]}
                           for k, v in dims.items()},
            "exact_collision": exact, "near_hits": c_hits,
            "corpus_size": len(samples),
        }
        Path(args.json_out).write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
        print("机读报告: %s" % args.json_out)
    return 1 if exact else 0


if __name__ == "__main__":
    sys.exit(main())

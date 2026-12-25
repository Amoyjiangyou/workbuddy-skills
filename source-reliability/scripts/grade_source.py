#!/usr/bin/env python3
"""证据采信分级器：把 SKILL.md 的判定规则落成确定性脚本（v2.2.0）。

用法:
    python grade_source.py --input records.json [--detail] [--json OUT] [--ledger OUT.csv]

records.json 是一个列表（或 {"records": [...]}），每条至少：
    id              记录标识
    url             候选原文 URL（可回溯性输入；"能不能打开"由人核，脚本只验形态）
    item_date       信息自带的日期（YYYY-MM-DD 或含年份的可解析文本）
    author          发布者／当事人身份
    flaw            具体缺陷描述
    repost          是否转载（true=二手）

可选字段：
    cultivar        该证据需要坐实的品种全名限定词（如"周至徐香"）
    text            证据原文（用于检查限定词是否齐全；也作引文比对原文的缺省来源）
    quote           引文（必须是原文的逐字连续子串；含省略号拼接/改写 -> 封顶 sampled）
    source_text     引文所对应的原文（缺省回退到 text）
    claim           断言标识：同一条断言的多个来源写同一个 claim（分组核同源/冲突）
    value           该来源给出的值/说法（同 claim 内不同值 -> conflict 双列）
    collected_date  采集日期（与 item_date 算差值，只报 age_days，不设阈值）

判定规则（确定性，全部可在 test/selftest.py 复现）：

  四要素
    [1] 可回溯      url 以 http(s):// 开头
    [2] 逐条日期    item_date 可解析为日期（只有 collected/updated 而无 item_date 不算，
                    这就是滑倒点一：采集日当信息日期）
    [3] 可归属含病灶 author 非空 且 flaw 非笼统（不在笼统词表且长度 >= 6）
    [4] 非二手      repost 不为 true

  分级
    四项全过                          -> verified
    过 2-3 项                         -> sampled
    过 0-1 项                         -> inferred

  封顶规则（命中则封顶 sampled）
    滑倒点一  缺 item_date（只有采集日/更新日）-> 封顶 sampled
    滑倒点二  指定了 cultivar 而 text 里只出现通名、未出现品种全名 -> 封顶 sampled
    引文核验  给了 quote：
                - 原文里逐字连续命中       -> 通过（记 offset）
                - 含省略号（.../…）拼接    -> 封顶 sampled
                - 非逐字（改写/近似）      -> 封顶 sampled
                - 无原文可核               -> 封顶 sampled

  同源独立计数（同 claim 分组）
    同源判据：同 host / 相同非空 quote / 相同非空 text，任一即并入同源簇
    独立源数 = 含可回溯 URL 的簇数；< 2 -> 标 single-origin（不许称多方印证）

  冲突 + 时效
    同 claim 内 value 不同 -> conflict（双列，不自动采信）
    item_date 与 collected_date 都给了 -> 报 age_days；item_date 晚于采集日 -> date_anomaly

输出每条一行：`[verified|sampled|inferred] <id> <理由>`，附 claim 组级提示与汇总。
退出码: 0 = 跑完（分级本身不是错误）；2 = 输入文件不可读。
"""
import sys
import os
import json
import re
import csv
import argparse
import datetime
from difflib import SequenceMatcher
from urllib.parse import urlparse

GENERIC_FLAWS = {"质量差", "不好", "有问题", "差", "一般", "不行", "差评"}
# 占位名不是身份：SKILL.md 要求"说得出发布者／当事人身份"，"网友/匿名"不算
ANON_AUTHORS = {"网友", "匿名", "用户", "路人", "匿名用户", "unknown", "anonymous",
                "佚名", "某网友"}
URL_RE = re.compile(r"^https?://\S+$")
DATE_RE = re.compile(r"\b(20\d{2})\s*[-/年.]\s*(1[0-2]|0?[1-9])(?:\s*[-/月.]\s*(3[01]|[12]\d|0?[1-9]))?")
ELLIPSIS_RE = re.compile(r"(\.{3,}|…+|⋯+)")


def _norm_ws(s) -> str:
    """折叠连续空白；引文比对以折叠后文本为准（原文换行不算差异）。"""
    return re.sub(r"\s+", " ", str(s or "")).strip()


def has_item_date(rec) -> bool:
    """滑倒点一的判定：必须有信息自带日期；采集日/更新日不算。"""
    v = str(rec.get("item_date", "")).strip()
    return bool(v) and bool(DATE_RE.search(v))


def traceable(rec) -> bool:
    return bool(URL_RE.match(str(rec.get("url", "")).strip()))


def attributable(rec) -> bool:
    author = str(rec.get("author", "")).strip()
    flaw = str(rec.get("flaw", "")).strip()
    return (bool(author) and author.lower() not in ANON_AUTHORS
            and bool(flaw) and flaw not in GENERIC_FLAWS and len(flaw) >= 6)


def first_hand(rec) -> bool:
    return not bool(rec.get("repost"))


def cultivar_qualifies(rec) -> bool:
    """滑倒点二：通名不认品种。指定了品种而原文没出现全名 -> False。"""
    cultivar = str(rec.get("cultivar", "")).strip()
    if not cultivar:
        return True
    text = str(rec.get("text", "") or rec.get("flaw", ""))
    return cultivar in text


def quote_check(rec):
    """引文逐字核验。无 quote 字段返回 None（不适用，不降级）。

    status:
      verified        逐字连续命中原文（空白折叠后），offset 为折叠原文中的 [start, end)
      ellipsis_stitch 引文含省略号 -> 拼接，不算逐字（segments/segments_hit 给各段是否命中）
      mismatch        不是原文连续子串（改写/近似），附 similarity
      no_source_text  给了引文但没有原文可对照
    """
    quote = str(rec.get("quote", "") or "").strip()
    if not quote:
        return None
    src = str(rec.get("source_text") or rec.get("text") or "")
    if not src.strip():
        return {"status": "no_source_text", "offset": None}
    if ELLIPSIS_RE.search(quote):
        segs = [s.strip() for s in ELLIPSIS_RE.split(quote) if s.strip()]
        ns = _norm_ws(src)
        hit = [_norm_ws(s) in ns for s in segs]
        return {"status": "ellipsis_stitch", "offset": None,
                "segments": segs, "segments_hit": hit}
    nq, ns = _norm_ws(quote), _norm_ws(src)
    idx = ns.find(nq)
    if idx >= 0:
        return {"status": "verified", "offset": [idx, idx + len(nq)],
                "matched_text": nq}
    return {"status": "mismatch", "offset": None,
            "similarity": round(SequenceMatcher(None, nq, ns).ratio(), 3)}


def _parse_date(s):
    m = DATE_RE.search(str(s or ""))
    if not m:
        return None
    y, mo = int(m.group(1)), int(m.group(2))
    d = int(m.group(3)) if m.group(3) else 1
    try:
        return datetime.date(y, mo, d)
    except ValueError:
        return None


def timeliness(rec):
    """时效只报差值，不设硬阈值；item_date 晚于采集日 -> date_anomaly。"""
    item = _parse_date(rec.get("item_date"))
    coll = _parse_date(rec.get("collected_date"))
    out = {}
    if item is None:
        return out
    out["item_date"] = item.isoformat()
    if coll is not None:
        age = (coll - item).days
        out["collected_date"] = coll.isoformat()
        out["age_days"] = age
        out["date_anomaly"] = age < 0
    return out


def grade(rec) -> dict:
    checks = [
        ("可回溯", traceable(rec)),
        ("逐条日期", has_item_date(rec)),
        ("可归属含病灶", attributable(rec)),
        ("非二手", first_hand(rec)),
    ]
    passed = [name for name, ok in checks if ok]
    n = len(passed)
    if n == 4:
        g = "verified"
    elif n >= 2:
        g = "sampled"
    else:
        g = "inferred"
    caps = []
    if "逐条日期" not in passed:
        caps.append("缺逐条日期（滑倒点一：采集日不等于信息日期）")
    if not cultivar_qualifies(rec):
        caps.append("通名不认品种（滑倒点二：缺限定词 %s）"
                    % rec.get("cultivar", ""))
    qc = quote_check(rec)
    if qc:
        st = qc["status"]
        if st == "ellipsis_stitch":
            caps.append("引文含省略号拼接（不是逐字连续原文）")
        elif st == "mismatch":
            caps.append("引文非逐字命中原文（改写/近似，similarity=%s）"
                        % qc.get("similarity"))
        elif st == "no_source_text":
            caps.append("给了引文但没有原文可核")
    if caps and g == "verified":
        g = "sampled"
    missing = [name for name, ok in checks if not ok]
    reason = ("四要素全齐" if g == "verified" and not caps else
              "过 %d 项（%s）" % (n, "、".join(passed) if passed else "无"))
    if caps:
        reason += "；封顶 sampled：" + "；".join(caps)
    elif g == "inferred":
        reason += "，只是线索，不许下结论、不许动手"
    elif g == "sampled":
        reason += "，仅作旁证，不许当事实写"
    return {"id": str(rec.get("id", "?")), "grade": g,
            "missing": missing, "reason": reason,
            "checks": {name: ok for name, ok in checks},
            "caps": caps, "quote": qc, "timeliness": timeliness(rec)}


def _claim_key(rec) -> str:
    return _norm_ws(rec.get("claim"))


def _host(rec) -> str:
    u = str(rec.get("url", "") or "").strip()
    if not URL_RE.match(u):
        return ""
    h = (urlparse(u).netloc or "").lower()
    return h[4:] if h.startswith("www.") else h


def analyze_claims(records):
    """按 claim 分组：同源独立计数 + 冲突。

    返回 (claims_list, per_record_map)。每组含：
      claim, ids, independent_sources,
      status(multi-source|single-origin|no-url|unclaimed),
      conflict(bool), conflict_values([{value, ids}]), clusters, note
    """
    groups = {}
    for i, rec in enumerate(records):
        ck = _claim_key(rec)
        if not ck:
            key = "__unclaimed__:%d:%s" % (i, rec.get("id", i))
            groups[key] = {"claim": "", "unclaimed": True, "items": [rec]}
        else:
            groups.setdefault(ck, {"claim": ck, "unclaimed": False, "items": []})
            groups[ck]["items"].append(rec)

    claims = []
    rec_map = {}
    for grp in groups.values():
        items = grp["items"]
        n = len(items)
        parent = list(range(n))

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        hosts = [_host(r) for r in items]
        quotes = [_norm_ws(r.get("quote")) for r in items]
        texts = [_norm_ws(r.get("text") or r.get("source_text")) for r in items]
        for i in range(n):
            for j in range(i + 1, n):
                same = False
                if hosts[i] and hosts[i] == hosts[j]:
                    same = True
                elif quotes[i] and quotes[i] == quotes[j]:
                    same = True
                elif texts[i] and texts[i] == texts[j]:
                    same = True
                if same:
                    union(i, j)
        clusters = {}
        for i in range(n):
            clusters.setdefault(find(i), []).append(i)
        independent = sum(1 for members in clusters.values()
                          if any(hosts[i] for i in members))

        distinct = {}
        for r in items:
            nv = _norm_ws(r.get("value"))
            if nv:
                distinct.setdefault(nv, {"value": r.get("value"), "ids": []})
                distinct[nv]["ids"].append(str(r.get("id", "?")))
        conflict = len(distinct) > 1
        conflict_values = list(distinct.values()) if conflict else []

        if grp["unclaimed"]:
            status = "unclaimed"
            note = "未给 claim，无法做同源/冲突核对"
        elif independent >= 2:
            status = "multi-source"
            note = "独立源 %d（%s）" % (
                independent, "、".join(h for h in dict.fromkeys(hosts) if h))
        elif independent == 1:
            status = "single-origin"
            note = "single-origin：独立源仅 1（同源转载不算独立来源）"
        else:
            status = "no-url"
            note = "无可回溯 URL，无法计独立源"

        entry = {"claim": grp["claim"], "ids": [str(r.get("id", "?")) for r in items],
                 "independent_sources": independent, "status": status,
                 "conflict": conflict, "conflict_values": conflict_values,
                 "note": note,
                 "clusters": [[str(items[i].get("id", "?")) for i in members]
                              for members in clusters.values()]}
        claims.append(entry)
        for rid in entry["ids"]:
            rec_map[rid] = entry
    return claims, rec_map


def load_records(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("records", [])
    if not isinstance(data, list):
        raise ValueError("输入须为列表或含 records 键的对象")
    return data


def write_ledger(path, records, results, rec_map):
    cols = ["id", "claim", "grade", "quote_status", "quote_offset",
            "claim_status", "independent_sources", "conflict", "age_days", "reason"]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for rec, res in zip(records, results):
            rid = res["id"]
            ent = rec_map.get(rid, {})
            qc = res.get("quote") or {}
            q_off = ""
            if qc.get("offset"):
                q_off = "%d-%d" % (qc["offset"][0], qc["offset"][1])
            age = res.get("timeliness", {}).get("age_days", "")
            w.writerow([rid, _claim_key(rec), res["grade"],
                        qc.get("status", ""), q_off,
                        ent.get("status", ""), ent.get("independent_sources", ""),
                        "yes" if ent.get("conflict") else "no",
                        age, res["reason"]])


def main():
    ap = argparse.ArgumentParser(description="证据采信分级器（source-reliability v2.2.0）")
    ap.add_argument("--input", required=True, help="records.json 路径")
    ap.add_argument("--detail", action="store_true", help="逐条列缺失要素、引文与时效")
    ap.add_argument("--json", dest="out_json", default="",
                    help="把逐条判定与 claim 组级分析落盘为 JSON（留痕/复用）")
    ap.add_argument("--ledger", default="",
                    help="把证据台账落盘为 CSV（id/claim/grade/quote_status...）")
    args = ap.parse_args()

    try:
        records = load_records(args.input)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("输入不可读: %s" % exc)
        sys.exit(2)

    results = [grade(r) for r in records]
    claims, rec_map = analyze_claims(records)

    for r in results:
        print("[%s] %s  %s" % (r["grade"], r["id"], r["reason"]))
        if args.detail:
            if r["missing"]:
                print("      缺: %s" % "、".join(r["missing"]))
            qc = r.get("quote")
            if qc:
                if qc["status"] == "verified":
                    print("      引文: 逐字命中 offset=%s" % qc["offset"])
                else:
                    print("      引文: %s" % qc["status"])
            tl = r.get("timeliness") or {}
            if tl.get("age_days") is not None:
                print("      时效: item=%s collected=%s age_days=%d%s"
                      % (tl["item_date"], tl["collected_date"], tl["age_days"],
                         "（date_anomaly：信息日期晚于采集日）"
                         if tl.get("date_anomaly") else ""))

    for c in claims:
        if c["status"] == "unclaimed":
            continue
        print("断言「%s」: %s" % (c["claim"], c["note"]))
        if c["conflict"]:
            print("  冲突(conflict): " + " | ".join(
                "%s=%s" % ("/".join(v["ids"]), v["value"]) for v in c["conflict_values"]))

    counts = {g: sum(1 for r in results if r["grade"] == g)
              for g in ("verified", "sampled", "inferred")}
    print("汇总: verified %d / sampled %d / inferred %d / 共 %d 条"
          % (counts["verified"], counts["sampled"], counts["inferred"], len(results)))
    print("提醒: verified 可写进结论；sampled 只作旁证；inferred 不许下结论、不许实施动作。")

    if args.out_json:
        with open(args.out_json, "w", encoding="utf-8", newline="") as f:
            json.dump({"results": results, "claims": claims, "summary": counts},
                      f, ensure_ascii=False, indent=1)
        print("判定已落盘 %s" % args.out_json)

    if args.ledger:
        write_ledger(args.ledger, records, results, rec_map)
        print("台账已落盘 %s" % args.ledger)

    sys.exit(0)


if __name__ == "__main__":
    main()

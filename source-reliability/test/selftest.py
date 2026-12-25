#!/usr/bin/env python3
"""selftest：沙盘自检 21 条断言，钉死 grade_source 的四要素、封顶规则、
引文逐字核验、同源独立计数、冲突/时效与台账输出。

跑法: python test/selftest.py，全过打 21/21 PASS。沙盘跑完即删。
"""
import os
import sys
import json
import csv
import shutil
import tempfile
import subprocess
from contextlib import contextmanager

HERE = os.path.dirname(os.path.abspath(__file__))            # test/
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")     # scripts/
sys.path.insert(0, SCRIPTS)
from grade_source import grade, analyze_claims, quote_check  # noqa: E402

_results = []


def check(name, fn):
    try:
        ok, why = fn()
    except Exception as exc:  # noqa: BLE001
        ok, why = False, "%s: %s" % (type(exc).__name__, exc)
    _results.append((name, ok, why))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, "  " + why if why else ""))


FULL = {"id": "r1", "url": "https://tousu.example.com/s/1",
        "item_date": "2026-11-30", "author": "投诉人王先生",
        "flaw": "猕猴桃到货 12 枚中 5 枚软腐", "repost": False}

TEXT = "2026年11月30日 投诉：猕猴桃到货 12 枚中 5 枚软腐，要求退款。"


def t_full_verified():
    g = grade(FULL)
    return g["grade"] == "verified" and not g["missing"], g["reason"]


def t_collected_date_trap():
    """滑倒点一：只有采集日没有 item_date -> 封顶 sampled。"""
    rec = dict(FULL, id="r2", item_date="", collected_date="2026-12-13")
    g = grade(rec)
    return (g["grade"] == "sampled"
            and "滑倒点一" in g["reason"]), "%s | %s" % (g["grade"], g["reason"])


def t_generic_name_trap():
    """滑倒点二：需要坐实'周至徐香'而原文只有通名'猕猴桃' -> 封顶 sampled。"""
    rec = dict(FULL, id="r3", cultivar="周至徐香")
    g = grade(rec)
    return (g["grade"] == "sampled"
            and "滑倒点二" in g["reason"]), "%s | %s" % (g["grade"], g["reason"])


def t_cultivar_named_ok():
    """原文带了品种全名 -> 滑倒点二不触发，仍 verified。"""
    rec = dict(FULL, id="r4", cultivar="周至徐香",
               text="周至徐香猕猴桃到货 12 枚中 5 枚软腐")
    g = grade(rec)
    return g["grade"] == "verified", g["reason"]


def t_repost_sampled():
    """转载（二手）-> 缺'非二手'，3 项 -> sampled。"""
    rec = dict(FULL, id="r5", repost=True)
    g = grade(rec)
    return g["grade"] == "sampled", g["reason"]


def t_lead_inferred():
    """只有线索：无 URL 无日期 -> 0-1 项 -> inferred。"""
    rec = {"id": "r6", "author": "网友", "flaw": "说果子有问题"}
    g = grade(rec)
    return g["grade"] == "inferred", g["reason"]


def t_generic_flaw_not_attributable():
    """笼统病灶不算'可归属含病灶'：'质量差' -> 3 项 -> sampled。"""
    rec = dict(FULL, id="r7", flaw="质量差")
    g = grade(rec)
    return (g["grade"] == "sampled"
            and "可归属含病灶" in g["missing"]), "%s 缺=%s" % (
        g["grade"], g["missing"])


def t_no_url_inferred():
    """只有日期和作者、不可回溯 -> 2 项 -> sampled 边界核对：不许 verified。"""
    rec = {"id": "r8", "item_date": "2026-12-01", "author": "李女士",
           "flaw": "果实腐烂流水", "repost": False}
    g = grade(rec)
    return g["grade"] == "sampled", g["reason"]


def t_cli_output_format():
    """CLI 输出每条必须带 [verified|sampled|inferred] 前缀，汇总行齐全。"""
    with _sandbox() as d:
        p = os.path.join(d, "records.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump([FULL, dict(FULL, id="r9", repost=True),
                       {"id": "r10", "author": "匿名"}], f, ensure_ascii=False)
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "grade_source.py"),
                            "--input", p], capture_output=True, text=True,
                           encoding="utf-8")
        out = r.stdout
        lines = [l for l in out.splitlines() if l.startswith("[")]
        pref = all(l.split("]")[0][1:] in ("verified", "sampled", "inferred")
                   for l in lines)
        return (r.returncode == 0 and len(lines) == 3 and pref
                and "汇总: verified 1 / sampled 1 / inferred 1" in out), \
            "exit=%d 行=%d" % (r.returncode, len(lines))


def t_cli_json_out():
    with _sandbox() as d:
        p = os.path.join(d, "records.json")
        o = os.path.join(d, "out.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump([FULL], f, ensure_ascii=False)
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "grade_source.py"),
                            "--input", p, "--json", o],
                           capture_output=True, text=True, encoding="utf-8")
        with open(o, encoding="utf-8") as f:
            res = json.load(f)
        return (r.returncode == 0
                and res["results"][0]["grade"] == "verified"
                and res["summary"]["verified"] == 1
                and "claims" in res), "exit=%d" % r.returncode


def t_quote_verified_offset():
    """引文逐字命中：verified 且 offset 指向原文中的连续片段。"""
    rec = dict(FULL, id="q1", text=TEXT, quote="猕猴桃到货 12 枚中 5 枚软腐")
    g = grade(rec)
    qc = g["quote"]
    off = qc.get("offset") if qc else None
    want = TEXT.find("猕猴桃到货 12 枚中 5 枚软腐")
    return (g["grade"] == "verified" and qc["status"] == "verified"
            and off == [want, want + len("猕猴桃到货 12 枚中 5 枚软腐")]), \
        "%s %s 期望 %s" % (g["grade"], qc, [want, want + len("猕猴桃到货 12 枚中 5 枚软腐")])


def t_quote_ellipsis_stitch():
    """引文含省略号拼接 -> 封顶 sampled，即使各段都能命中原文。"""
    rec = dict(FULL, id="q2", text=TEXT,
               quote="猕猴桃到货...要求退款")
    g = grade(rec)
    return (g["grade"] == "sampled" and g["quote"]["status"] == "ellipsis_stitch"
            and "省略号" in g["reason"]), "%s | %s" % (g["grade"], g["reason"])


def t_quote_mismatch():
    """引文改写（非逐字）-> 封顶 sampled，相似度入 reasons。"""
    rec = dict(FULL, id="q3", text=TEXT,
               quote="猕猴桃到货 12 枚中 6 枚软腐")
    g = grade(rec)
    return (g["grade"] == "sampled" and g["quote"]["status"] == "mismatch"
            and "非逐字" in g["reason"]), "%s | %s" % (g["grade"], g["reason"])


def t_quote_no_source():
    """给了引文但没有原文可核 -> 封顶 sampled。"""
    rec = dict(FULL, id="q4", quote="猕猴桃到货 12 枚中 5 枚软腐")
    g = grade(rec)
    return (g["grade"] == "sampled"
            and g["quote"]["status"] == "no_source_text"), \
        "%s | %s" % (g["grade"], g["reason"])


def t_same_host_single_origin():
    """同 claim 两条同 host -> 独立源 1 -> single-origin。"""
    r1 = dict(FULL, id="c1", claim="到货软腐率", value="5/12",
              url="https://tousu.example.com/s/1")
    r2 = dict(FULL, id="c2", claim="到货软腐率", value="5/12",
              url="https://tousu.example.com/s/2")
    claims, _ = analyze_claims([r1, r2])
    c = claims[0]
    return (c["status"] == "single-origin" and c["independent_sources"] == 1), \
        "%s | %s" % (c["status"], c["note"])


def t_same_quote_diff_host_same_origin():
    """同 claim 不同 host 但 quote 完全相同（同稿转载）-> 同源，仍 single-origin。"""
    r1 = dict(FULL, id="c3", claim="价格", value="12.8",
              url="https://a.example.com/p/1", quote="当日批发价 12.8 元每斤")
    r2 = dict(FULL, id="c4", claim="价格", value="12.8",
              url="https://b.example.com/p/9", quote="当日批发价 12.8 元每斤")
    claims, _ = analyze_claims([r1, r2])
    c = claims[0]
    return (c["status"] == "single-origin"
            and c["independent_sources"] == 1), "%s | %s" % (c["status"], c["clusters"])


def t_multi_source():
    """同 claim 两个不同 host、不同 quote -> 独立源 2 -> multi-source。"""
    r1 = dict(FULL, id="c5", claim="价格", value="12.8",
              url="https://a.example.com/p/1", quote="当日批发价 12.8 元每斤")
    r2 = dict(FULL, id="c6", claim="价格", value="12.8",
              url="https://b.example.com/p/9", quote="市场日报：每斤 12.8 元")
    claims, _ = analyze_claims([r1, r2])
    c = claims[0]
    return (c["status"] == "multi-source"
            and c["independent_sources"] == 2), "%s | %s" % (c["status"], c["note"])


def t_conflict():
    """同 claim 两个来源 value 不同 -> conflict 双列，不自动采信。"""
    r1 = dict(FULL, id="c7", claim="价格", value="12.8",
              url="https://a.example.com/p/1", quote="当日批发价 12.8 元每斤")
    r2 = dict(FULL, id="c8", claim="价格", value="15.6",
              url="https://b.example.com/p/9", quote="市场日报：每斤 15.6 元")
    claims, _ = analyze_claims([r1, r2])
    c = claims[0]
    vals = {v["value"] for v in c["conflict_values"]}
    return (c["conflict"] and vals == {"12.8", "15.6"}), \
        "conflict=%s vals=%s" % (c["conflict"], vals)


def t_timeliness():
    """时效只报差值：item_date 早于采集日 -> age_days>0；晚于采集日 -> date_anomaly。"""
    g1 = grade(dict(FULL, id="t1", item_date="2026-11-01",
                    collected_date="2026-12-13"))
    g2 = grade(dict(FULL, id="t2", item_date="2026-12-20",
                    collected_date="2026-12-13"))
    tl1, tl2 = g1["timeliness"], g2["timeliness"]
    return (tl1.get("age_days") == 42 and tl1.get("date_anomaly") is False
            and tl2.get("age_days") == -7 and tl2.get("date_anomaly") is True), \
        "%s | %s" % (tl1, tl2)


def t_unclaimed_not_flagged():
    """没给 claim 的记录不误报 single-origin。"""
    claims, _ = analyze_claims([FULL, dict(FULL, id="u2")])
    return all(c["status"] == "unclaimed" for c in claims), \
        str([c["status"] for c in claims])


def t_cli_ledger_and_claim_lines():
    """CLI：--ledger 落 CSV（表头+行数）、stdout 有 single-origin 与冲突行。"""
    with _sandbox() as d:
        p = os.path.join(d, "records.json")
        led = os.path.join(d, "ledger.csv")
        recs = [
            dict(FULL, id="k1", claim="价格", value="12.8",
                 url="https://a.example.com/p/1", quote="当日批发价 12.8 元每斤"),
            dict(FULL, id="k2", claim="价格", value="15.6",
                 url="https://b.example.com/p/9", quote="市场日报：每斤 15.6 元"),
            dict(FULL, id="k3", claim="到货软腐率", value="5/12",
                 url="https://tousu.example.com/s/1"),
            dict(FULL, id="k4", claim="到货软腐率", value="5/12",
                 url="https://tousu.example.com/s/2"),
        ]
        with open(p, "w", encoding="utf-8") as f:
            json.dump(recs, f, ensure_ascii=False)
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "grade_source.py"),
                            "--input", p, "--ledger", led, "--detail"],
                           capture_output=True, text=True, encoding="utf-8")
        with open(led, encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f))
        ok_csv = (rows[0] == ["id", "claim", "grade", "quote_status", "quote_offset",
                              "claim_status", "independent_sources", "conflict",
                              "age_days", "reason"] and len(rows) == 5)
        return (r.returncode == 0 and ok_csv
                and "single-origin" in r.stdout
                and "冲突(conflict)" in r.stdout), \
            "exit=%d 行=%d" % (r.returncode, len(rows))



@contextmanager
def _sandbox():
    d = tempfile.mkdtemp(prefix="sr-selftest-")
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main():
    print("== source-reliability selftest ==")
    check("四要素齐 -> verified", t_full_verified)
    check("滑倒点一：采集日冒充信息日期 -> 封顶 sampled", t_collected_date_trap)
    check("滑倒点二：通名不认品种 -> 封顶 sampled", t_generic_name_trap)
    check("品种全名齐全 -> 滑倒点二不触发", t_cultivar_named_ok)
    check("转载二手 -> sampled", t_repost_sampled)
    check("只有线索 -> inferred", t_lead_inferred)
    check("笼统病灶不算可归属", t_generic_flaw_not_attributable)
    check("不可回溯不许 verified", t_no_url_inferred)
    check("CLI 输出格式带前缀与汇总", t_cli_output_format)
    check("--json 落盘可复用（含 claims）", t_cli_json_out)
    check("引文逐字命中 -> verified + offset", t_quote_verified_offset)
    check("引文省略号拼接 -> 封顶 sampled", t_quote_ellipsis_stitch)
    check("引文改写非逐字 -> 封顶 sampled", t_quote_mismatch)
    check("引文无原文可核 -> 封顶 sampled", t_quote_no_source)
    check("同 claim 同 host -> single-origin", t_same_host_single_origin)
    check("同 claim 异 host 同引文 -> single-origin", t_same_quote_diff_host_same_origin)
    check("同 claim 异 host 异引文 -> multi-source", t_multi_source)
    check("同 claim 不同 value -> conflict 双列", t_conflict)
    check("时效只报差值 + date_anomaly", t_timeliness)
    check("未给 claim 不误报 single-origin", t_unclaimed_not_flagged)
    check("CLI --ledger 台账与冲突/single-origin 行", t_cli_ledger_and_claim_lines)
    ok = sum(1 for _n, o, _w in _results if o)
    print("== %d/%d PASS ==" % (ok, len(_results)))
    sys.exit(0 if ok == len(_results) else 1)


if __name__ == "__main__":
    main()

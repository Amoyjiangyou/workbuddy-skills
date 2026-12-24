#!/usr/bin/env python3
"""授权结论单：把三方对账 + 许可判定变成一张能交出去、客户看得懂的认定单。

证据源直接复用 audit_proofs.reconcile()，许可判定复用 license_profile——
同一份证据与同一份事实库，不另立口径。

每条素材给四样东西（不是只打红叉）：
  结论     ✅ 可交付 / ⚠️ 需处理 / ❌ 不可用 / ❓ 需人工确认
  物证     实盘 / 证内 / 台账 三方指纹并排，谁对不上肉眼可查
  缺口     缺的是哪种权利或哪一环（物证环 + 许可环分开写）
  补救     改什么、去哪补、费用形态（不代报价）

物证环与许可环一票否决顺序：❌ > ❓ > ⚠️ > ✅。

用法:
    python conclusion_sheet.py --ledger photos.json --assets DIR --proofs DIR \
        [--use commercial|editorial|commercial-derivative|personal] \
        [--ban BY-SA "CC BY-NC"] [--as-of 2026-12-14] \
        [--out 结论单.md] [--csv 结论单.csv] [--runner 复核人]

退出码: 0 = 全部可交付；1 = 存在非可交付项；2 = 输入错误。
"""
import sys
import os
import csv
import datetime
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_proofs import reconcile, expired_items, AuditInputError   # noqa: E402
from license_profile import judge, cross_check, risk_of, DAMAGES_REF   # noqa: E402

# 物证环：判定 → (结论档, 缺口描述)
EVIDENCE = {
    "consistent":   ("✅ 可交付", "—"),
    "stale":        ("⚠️ 需处理", "凭证指向旧图：证内指纹与本件不符"),
    "ledger_nofp":  ("⚠️ 需处理", "台账未登指纹：三方对账缺一环"),
    "disk_miss":    ("⚠️ 需处理", "盘上无实物：台账有登记但文件找不到"),
    "nofp":         ("❓ 需人工确认", "凭证无 sha16：无法证明这份凭证指向本件"),
    "ledger_bad":   ("❓ 需人工确认", "台账残条：缺 file 字段，无法对账"),
    "missing":      ("❌ 不可用", "无授权凭证：授权链没有起点"),
    "drift":        ("❌ 不可用", "凭证指向别件：本件没有有效授权"),
}

# 物证环的补救动作（只改凭证/台账的，不动实物）
REMEDY = {
    "consistent": "—",
    "stale": "改凭证文本指向新图（图与台账不动）",
    "ledger_nofp": "台账补登实盘 sha256",
    "disk_miss": "补回实物，或从台账撤条",
    "nofp": "回原授权页补记 sha16",
    "ledger_bad": "补齐 file 字段后重核",
    "missing": "取授权凭证（原下载账户的 License history 可导出）；无授权则换件"
               "→ Unsplash/Pexels/Pixabay（免费，禁转售原图）或 stock.adobe.com / "
               "shutterstock.com（约 $10–30/张）",
    "drift": "为该件新建专属凭证；确认是否误贴了他件的授权",
}

USE_ZH = {"commercial": "商用", "editorial": "编辑用途",
          "commercial-derivative": "商用且改编", "personal": "个人用途"}
VERDICT_ZH = {"PASS": "通过", "FAIL": "不支持", "UNKNOWN": "待确认"}


def _stem(p):
    return os.path.splitext(os.path.basename(p or ""))[0]


def build_rows(result, expired, invalid_expiry, use):
    """物证环 × 许可环合成逐素材四档结论。"""
    cat_of = {}
    for cat, ids in result["categories"].items():
        for iid in ids:
            cat_of[iid] = cat
    banned_ids = {b["proof"] for b in result["banned"]}
    exp_ids, inv_ids = set(expired), set(invalid_expiry)

    rows = []
    for r in result["detail"]:
        iid, item, proof = r["id"], r["item"], (r["proof"] or {})
        cat = cat_of.get(iid, "consistent")
        verdict, gap = EVIDENCE.get(cat, ("❓ 需人工确认", "判定缺失"))
        remedy = REMEDY.get(cat, "人工复核")

        # ---- 禁项 + 到期（授权状态轴）----
        if iid in banned_ids or _stem(iid) in banned_ids:
            verdict, gap = "❌ 不可用", "命中禁项许可（项目禁止使用的授权类型）"
            remedy = "换证或换素材：该许可类型被项目口径排除"
        if iid in inv_ids and verdict[0] != "❌":
            verdict, gap = "❓ 需人工确认", "到期日格式无法解析（台账改 ISO 日期 YYYY-MM-DD）"
        if iid in exp_ids:
            verdict, gap = "❌ 不可用", "授权已过期：过期后的使用属超范围使用"
            remedy = "下架或续费；续费以供应商订单为准，不代采购"

        # ---- 许可环：类型 → 用途支持与否 + 授权链 ----
        lic_name = str(item.get("license") or proof.get("license") or "").strip()
        src_url = str(item.get("source") or proof.get("source") or "").strip()
        lic_v, lic_reasons, lic_prof = (judge(lic_name, use) if lic_name
                                        else ("UNKNOWN", ["台账与凭证均未登记许可类型"], None))
        cx_status, cx_msg = cross_check(lic_name, src_url) if lic_name else \
            ("NO_SOURCE", "无许可记录，授权链无从核对")

        lic_gap, lic_remedy = "", ""
        if lic_v == "FAIL":
            key = [x for x in lic_reasons if x.startswith("[结论]")]
            duty = [x for x in lic_reasons if x.startswith("[义务]")]
            lic_gap = "许可不支持「%s」用途：%s" % (
                USE_ZH.get(use, use),
                "，".join(x.split("] ", 1)[1] for x in key + duty))
            r_risk = risk_of(lic_name) or {}
            lic_remedy = r_risk.get("remedy", "换可商用授权或购买相应档位")
            if verdict[0] != "❌":
                verdict = "❌ 不可用"
        elif lic_v == "UNKNOWN":
            lic_gap = "许可类型%s" % ("未登记" if not lic_name else "无法识别（%s）" % lic_name)
            lic_remedy = "回来源页抄许可原文登记；识别不了就按需人工确认，不臆测"
            if verdict == "✅ 可交付":
                verdict = "❓ 需人工确认"
        else:
            duty = [x for x in lic_reasons if x.startswith("[义务]")]
            hint = [x for x in lic_reasons if x.startswith("[提示]")]
            if duty or hint:
                lic_gap = "；".join(x.split("] ", 1)[1] for x in duty + hint)
                if duty:
                    lic_remedy = "按许可要求在成品中落实署名/声明，并把位置登记进台账"

        if cx_status == "CONFLICT":
            lic_gap = (lic_gap + " ｜ " if lic_gap else "") + "来源与许可矛盾：%s" % cx_msg
            if verdict[0] != "❌":
                verdict = "❓ 需人工确认"
        elif cx_status == "NO_SOURCE":
            lic_gap = (lic_gap + " ｜ " if lic_gap else "") + "未登记来源页：授权链断在第一环"
            if verdict == "✅ 可交付":
                verdict = "⚠️ 需处理"
            if not lic_remedy:
                lic_remedy = "台账补登记素材在权利人站的原始页（非聚合站/网盘页）"
        elif cx_status == "UNVERIFIED":
            lic_gap = (lic_gap + " ｜ " if lic_gap else "") + cx_msg
            if verdict == "✅ 可交付":
                verdict = "❓ 需人工确认"
        # NOTE（同为可商用、仅义务不同）：不降档，只进缺口列供核对

        full_remedy = remedy if remedy != "—" else ""
        if lic_remedy:
            full_remedy = (full_remedy + " ｜ " + lic_remedy) if full_remedy else lic_remedy
        rows.append({
            "id": iid,
            "file": os.path.basename(str(item.get("file") or "")),
            "category": cat,
            "verdict": verdict,
            "gap": gap,
            "license_gap": lic_gap or "—",
            "remedy": full_remedy or "—",
            "license": lic_prof["license"] if lic_prof else (lic_name or "（未登记）"),
            "lic_verdict": VERDICT_ZH.get(lic_v, lic_v),
            "chain": cx_status,
            "disk_sha": (r["disk"] or "—"),
            "proof_sha": (r["proof_sha"] or "—"),
            "ledger_sha": (r["ledger_sha"] or "—"),
        })

    # 台账残条没进 detail（对账器在残条处提前 continue），结论单必须补行
    for iid in result["categories"]["ledger_bad"]:
        verdict, gap = EVIDENCE["ledger_bad"]
        rows.append({"id": iid, "file": "（无 file 字段）", "category": "ledger_bad",
                     "verdict": verdict, "gap": gap, "license_gap": "—",
                     "remedy": REMEDY["ledger_bad"], "license": "（未登记）",
                     "lic_verdict": "待确认", "chain": "NO_SOURCE",
                     "disk_sha": "—", "proof_sha": "—", "ledger_sha": "—"})
    return rows


def _tally(rows):
    order = ["✅ 可交付", "⚠️ 需处理", "❌ 不可用", "❓ 需人工确认"]
    return [(v, sum(1 for r in rows if r["verdict"] == v)) for v in order]


def _risk_section(rows):
    """客户知情：本次涉及许可的收费风险与补救，按许可聚合。"""
    seen = {}
    for r in rows:
        lic = r["license"]
        if lic in ("（未登记）", "—"):
            continue
        seen[lic] = seen.get(lic, 0) + 1
    if not seen:
        return []
    out = ["## 客户知情 · 收费风险与补救路径", "",
           "涉及许可：" + " / ".join("%s × %d" % (k, v) for k, v in seen.items()), ""]
    for lic in seen:
        r = risk_of(lic)
        if r is None:
            out.append("- **%s**：未收录风险档，需人工确认条款与费用" % lic)
            continue
        out.append("- **%s**（%s）" % (lic, r["grants"]))
        for t in r["traps"][:2]:
            out.append("  - 风险：%s" % t)
        out.append("  - 补救：%s" % r["remedy"])
    out += ["", "**判赔量级参考**：%s" % DAMAGES_REF,
            "", "价格形态为公开档位概括，**最终以官方报价为准**；本单不代报价、不代采购、不出法律意见。", ""]
    return out


def render_md(rows, meta):
    tally = _tally(rows)
    lines = [
        "# 素材授权结论单",
        "",
        "- 基准日：%s ｜ 判定用途：**%s**" % (meta["as_of"], USE_ZH.get(meta["use"], meta["use"])),
        "- 台账：%s（%d 条记录）" % (meta["ledger"], meta["n_items"]),
        "- 实盘：%s ／ 凭证：%s" % (meta["assets"], meta["proofs"]),
        "- 复核人：%s" % meta["runner"],
        "",
        "**结论：%s**" % " / ".join("%s %d 件" % (v, n) for v, n in tally),
        "",
        "| # | 素材 | 结论 | 许可 / 用途判定 | 实/证/台 sha16 | 缺口 | 补救 |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        sha = "%s / %s / %s" % (r["disk_sha"][:8], r["proof_sha"][:8], r["ledger_sha"][:8])
        if r["license_gap"] == "—":
            gap = r["gap"]
        elif r["gap"] == "—":
            gap = r["license_gap"]
        else:
            gap = r["gap"] + "；" + r["license_gap"]
        lines.append("| %d | %s | %s | %s（%s） | `%s` | %s | %s |" % (
            i, r["id"], r["verdict"], r["license"], r["lic_verdict"], sha, gap, r["remedy"]))
    lines += [
        "",
        "## 口径",
        "",
        "1. **物证环**：三方指纹同一件东西才算一致——盘上算一遍、证内记一遍、台账登一遍。",
        "2. **许可环**：许可类型 → 商用/署名/改编/传染 逐条按版权特征库判定，附条款出处可复查。",
        "3. **授权链**：来源必须是权利人页或官方经销商页；聚合站、搬运号、网盘标注的「免费商用」不构成授权。",
        "4. **一票否决**：物证环与许可环任一 ❌ 即不可交付；⚠️ 是改凭证/台账能修；❓ 是机器不臆测、须人工确认。",
        "5. 本单核物证、许可类型与授权链，**不出法律意见**；改编幅度、肖像/场所许可、条款争议仍需人工判定。",
        "",
    ]
    lines += _risk_section(rows)
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(
        prog="conclusion_sheet.py",
        description="授权结论单：物证对账 × 许可判定 × 授权链，逐素材给结论/缺口/补救。")
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--assets", required=True)
    ap.add_argument("--proofs", required=True)
    ap.add_argument("--use", default="commercial",
                    choices=list(USE_ZH), help="判定用途，默认商用")
    ap.add_argument("--ban", nargs="*", default=[])
    ap.add_argument("--sha-bytes", type=int, default=16)
    ap.add_argument("--as-of", default=None, metavar="YYYY-MM-DD")
    ap.add_argument("--out", default=None, metavar="结论单.md")
    ap.add_argument("--csv", default=None, metavar="结论单.csv")
    ap.add_argument("--runner", default="未署名")
    args = ap.parse_args()

    try:
        as_of = (datetime.date.fromisoformat(args.as_of) if args.as_of
                 else datetime.date.today())
    except ValueError:
        print("预检 FAIL — --as-of 需 YYYY-MM-DD，收到: %s" % args.as_of)
        sys.exit(2)

    try:
        result = reconcile(args.ledger, args.assets, args.proofs,
                           args.ban, args.sha_bytes)
    except AuditInputError as e:
        print("预检 FAIL — %s" % e.msg)
        sys.exit(2)
    except ValueError as e:
        print("预检 FAIL — 台账不是合法 JSON: %s" % e)
        sys.exit(2)

    expired, invalid_expiry = expired_items(result["detail"], as_of)
    rows = build_rows(result, expired, invalid_expiry, args.use)
    meta = {"as_of": str(as_of), "ledger": args.ledger, "n_items": len(rows),
            "assets": args.assets, "proofs": args.proofs, "runner": args.runner,
            "use": args.use}

    md = render_md(rows, meta)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="") as f:
            f.write(md)
        print("结论单已落盘: %s" % args.out)
    else:
        sys.stdout.write(md)

    if args.csv:
        with open(args.csv, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["id", "file", "verdict", "license", "license_verdict",
                        "chain", "disk_sha16", "proof_sha16", "ledger_sha16",
                        "gap", "license_gap", "remedy"])
            for r in rows:
                w.writerow([r["id"], r["file"], r["verdict"], r["license"],
                            r["lic_verdict"], r["chain"], r["disk_sha"],
                            r["proof_sha"], r["ledger_sha"], r["gap"],
                            r["license_gap"], r["remedy"]])
        print("结论单 CSV 已落盘: %s" % args.csv)

    tally = _tally(rows)
    print("结论: " + " / ".join("%s %d" % (v, n) for v, n in tally))
    all_ok = bool(rows) and all(r["verdict"] == "✅ 可交付" for r in rows)
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()

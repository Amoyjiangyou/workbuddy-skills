#!/usr/bin/env python3
"""台账—实盘—凭证三方对账器（物证健康轴）＋ 授权状态轴（禁项/可选到期）。

用法:
    python audit_proofs.py --ledger photos.json --assets DIR --proofs DIR \
        [--ban BY-SA "CC BY-NC"] [--sha-bytes 16] [--detail] \
        [--as-of 2026-12-14] [--record 复核留痕.json] [--runner 复核人]

两轴分开，各管各的：
  物证健康轴（八类判定，每条只落一病，优先级从先到后）：
    台账残条（无 file 字段）→ 实盘缺失（盘上找不到文件）→
    无凭证 → 凭证缺指纹 → 台账缺指纹 → 陈旧（证内==台账，实盘已换）→
    漂移（证内与台账、实盘都不一致）→ 一致。
  授权状态轴（不计入八类，单独成行）：
    禁项许可扫描（大小写不敏感）；
    授权过期——可选字段：台账条目有 expiry/到期 且早于基准日才算命中，
    没有该字段就跳过不报错（按实际工作流：无期限需求就不做提醒）。

复核留痕 --record：把运行时间、运行者、分类结果、逐文件三方指纹落成 JSON，
独立复核"谁跑的、什么时候跑、看到什么"有据可查。

结论单（scripts/conclusion_sheet.py）直接复用本文件的 reconcile()——
同一份证据源，绝不允许出现第二套口径。

v2.2.0 修复（selftest 钉死）：
  [3] 实盘文件读不到原来落进"一致"——现单列"实盘缺失"计 FAIL。
  [4] 台账缺 sha256 字段同样混进"一致"——现单列"台账缺指纹"。
  [5] 台账残条原来静默跳过——现单列进报告。
v2.1.0：[1] 陈旧判定大小写归一；[2] 凭证缺指纹单列。

退出码: 0 = 八类硬伤全为零且无禁项/过期残留；1 = 存在硬伤；2 = 用法/路径错误。
"""
import sys
import os
import re
import json
import hashlib
import argparse
import datetime


class AuditInputError(Exception):
    """输入路径/格式错误，退出码 2。"""

    def __init__(self, msg):
        super().__init__(msg)
        self.msg = msg


def load_ledger(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("items", data if isinstance(data, list) else [])


def file_sha(path, n):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:n]
    except OSError:
        return None


def parse_proof(text):
    info = {}
    m = re.search(r"sha16\s*[:：]\s*([0-9a-fA-F]+)", text)
    if m:
        info["sha16"] = m.group(1).lower()
    m = re.search(r"(?:目标|target)\s*[:：]\s*(\S+)", text)
    if m:
        info["target"] = m.group(1)
    m = re.search(r"(?:来源页|sourcePage)\s*[:：]\s*(\S+)", text)
    if m:
        info["source"] = m.group(1)
    m = re.search(r"(?:许可|授权|license)\s*[:：]\s*([^\n]+)", text, re.IGNORECASE)
    if m:
        info["license"] = m.group(1).strip()
    return info


def _parse_date(s):
    """ISO 日期解析；解析不了返回 None（不臆测，交结论单落 ❓）。"""
    try:
        return datetime.date.fromisoformat(str(s).strip())
    except (ValueError, TypeError):
        return None


def _precheck(ledger, assets, proofs):
    for label, p in (("台账", ledger), ("实盘目录", assets), ("凭证目录", proofs)):
        if not os.path.exists(p):
            raise AuditInputError("%s不存在: %s" % (label, p))
    if not os.path.isfile(ledger):
        raise AuditInputError("台账不是文件: %s" % ledger)
    if not os.path.isdir(assets) or not os.path.isdir(proofs):
        raise AuditInputError("实盘目录与凭证目录必须是目录")


def reconcile(ledger_path, assets_dir, proofs_dir, ban=(), n=16):
    """三方对账核心。返回结构化结果——结论单与对账器共用同一份证据源。"""
    _precheck(ledger_path, assets_dir, proofs_dir)
    items = load_ledger(ledger_path)

    proof_files = {}
    proof_texts = {}
    for name in os.listdir(proofs_dir):
        if name.endswith(".txt"):
            with open(os.path.join(proofs_dir, name), "r", encoding="utf-8") as f:
                t = f.read()
            proof_texts[name[:-4]] = t
            proof_files[name[:-4]] = parse_proof(t)

    cats = {k: [] for k in ("consistent", "stale", "drift", "missing",
                            "nofp", "disk_miss", "ledger_nofp", "ledger_bad")}
    detail_rows = []
    for item in items:
        iid = item.get("id") or item.get("name") or item.get("file", "")
        fname = item.get("file")
        if not fname:                                    # 修复[5]：残条不许静默
            cats["ledger_bad"].append(iid)
            continue
        disk = file_sha(os.path.join(assets_dir, os.path.basename(fname)), n)
        ledger_sha = str(item.get("sha256", "")).strip().lower()
        proof = (proof_files.get(iid)
                 or proof_files.get(os.path.splitext(os.path.basename(fname))[0]))
        if disk is None:                                 # 修复[3]：盘上没了单列
            cats["disk_miss"].append(iid)
        elif not proof:
            cats["missing"].append(iid)
        elif not proof.get("sha16"):                     # 修复[2]：缺指纹不混进一致
            cats["nofp"].append(iid)
        elif not ledger_sha:                             # 修复[4]：台账缺指纹单列
            cats["ledger_nofp"].append(iid)
        else:
            p_sha = proof.get("sha16")
            if p_sha[:n] != disk and p_sha[:n] == ledger_sha[:n]:
                cats["stale"].append(iid)
            elif p_sha[:n] != disk:
                cats["drift"].append(iid)
            else:
                cats["consistent"].append(iid)
        detail_rows.append({"id": iid, "disk": disk,
                            "proof_sha": (proof or {}).get("sha16"),
                            "ledger_sha": ledger_sha[:n] if ledger_sha else "",
                            "proof": proof or {},
                            "item": item})

    banned = []
    for name, text in proof_texts.items():
        for b in ban:
            if b.lower() in text.lower():
                banned.append({"proof": name, "term": b})
    return {"categories": cats, "detail": detail_rows, "banned": banned}


def expired_items(detail, as_of):
    """授权状态轴：只核台账明确登记的到期日。没有字段=跳过（可选），
    格式解析不了=返回 invalid 交结论单落 ❓，机器不臆测。"""
    expired, invalid = [], []
    for row in detail:
        raw = row["item"].get("expiry") or row["item"].get("到期")
        if raw is None:
            continue
        d = _parse_date(raw)
        if d is None:
            invalid.append(row["id"])
        elif d < as_of:
            expired.append(row["id"])
    return expired, invalid


def main():
    ap = argparse.ArgumentParser(
        prog="audit_proofs.py",
        description="台账—实盘—凭证三方对账器：核物证，不核条款。")
    ap.add_argument("--ledger", required=True, help="台账 JSON 路径")
    ap.add_argument("--assets", required=True, help="实盘根目录")
    ap.add_argument("--proofs", required=True, help="凭证文本目录")
    ap.add_argument("--ban", nargs="*", default=[], help="禁项许可关键词")
    ap.add_argument("--sha-bytes", type=int, default=16, help="指纹截取长度")
    ap.add_argument("--detail", action="store_true",
                    help="逐文件列出判定与三方指纹")
    ap.add_argument("--as-of", default=None, metavar="YYYY-MM-DD",
                    help="授权到期核对基准日（缺省今天；台账无 expiry 字段则整轴跳过）")
    ap.add_argument("--record", default=None, metavar="FILE",
                    help="复核留痕 JSON 落盘路径（独立复核留痕用）")
    ap.add_argument("--runner", default="未署名", metavar="名字",
                    help="运行者标识，随 --record 落盘")
    args = ap.parse_args()

    try:
        result = reconcile(args.ledger, args.assets, args.proofs,
                           args.ban, args.sha_bytes)
    except AuditInputError as e:
        print("预检 FAIL — %s" % e.msg)
        sys.exit(2)

    cats = result["categories"]
    zh = [("consistent", "一致"), ("stale", "陈旧"), ("drift", "漂移"),
          ("missing", "无凭证"), ("nofp", "凭证缺指纹")]
    zh2 = [("disk_miss", "实盘缺失"), ("ledger_nofp", "台账缺指纹"),
           ("ledger_bad", "台账残条")]
    print(" / ".join("%s %d %s" % (nm, len(cats[k]), cats[k]) for k, nm in zh))
    print(" / ".join("%s %d %s" % (nm, len(cats[k]), cats[k]) for k, nm in zh2))

    if args.detail:
        print("逐文件明细（实盘 sha16 / 证内 sha16 / 台账 sha16）")
        for row in result["detail"]:
            print("  %s\n    实盘 %s\n    证内 %s\n    台账 %s" % (
                row["id"], row["disk"] or "（读不到）",
                row["proof_sha"] or "（无指纹）", row["ledger_sha"] or "（无记录）"))

    print("禁项残留 %d %s" % (len(result["banned"]), result["banned"]))

    as_of = (datetime.date.fromisoformat(args.as_of) if args.as_of
             else datetime.date.today())
    expired, invalid_expiry = expired_items(result["detail"], as_of)
    print("授权过期 %d %s（到期字段可选：没登记就跳过）" % (len(expired), expired))
    if invalid_expiry:
        print("到期日格式无法解析 %d %s（交结论单落 ❓，机器不臆测）"
              % (len(invalid_expiry), invalid_expiry))

    hard = sum(len(v) for k, v in cats.items() if k != "consistent")
    ok = (hard == 0 and not result["banned"] and not expired)
    print("结论:", "PASS — 八类硬伤全为零，无禁项无过期" if ok
          else "FAIL — 存在硬伤，需换证/补台账/复核")

    if args.record:
        rec = {
            "time": datetime.datetime.now().isoformat(timespec="seconds"),
            "runner": args.runner,
            "as_of": str(as_of),
            "categories": dict(cats),
            "banned": result["banned"],
            "expired": expired,
            "expiry_invalid": invalid_expiry,
            "detail": [{"id": r["id"], "disk": r["disk"],
                        "proof_sha": r["proof_sha"], "ledger_sha": r["ledger_sha"]}
                       for r in result["detail"]],
            "conclusion": "PASS" if ok else "FAIL",
        }
        with open(args.record, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=2)
        print("复核留痕已落盘: %s" % args.record)

    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

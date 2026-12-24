#!/usr/bin/env python3
"""台账草稿生成器：扫实盘 + 凭证，反推一份台账初稿，降低手工录入。

没有台账就无从对账——这一步解决的是「从零建账」的入口问题。
生成时就把矛盾标出来，而不是让用户录完再发现：

  - 实盘每件算出 sha16（台账 sha256 字段直接填这个，不再手抄）
  - 同名凭证存在 → 自动填 proof_ref，并把凭证里的 sha16 拉出来比对：
    一致 → note「凭证指纹与实盘一致」
    不一致 → note「凭证指纹与实盘不符：改凭证或确认图是否已换」（这就是陈旧/漂移的种子）
  - 凭证缺 sha16 → note「凭证无指纹」
  - 台账要素（license / source / expiry）不臆测，统一填 [MISSING] 交人工补

--merge 已有台账：按 file 匹配，保留人工已填的非 [MISSING] 值，只补空缺与指纹。
--merge 不覆盖任何人工值，只填空。

用法:
    python ledger_draft.py --assets DIR --proofs DIR \
        [--out 台账草稿.json] [--merge 现有台账.json] [--sha-bytes 16]

退出码: 0 = 生成成功；2 = 路径/格式错误。
"""
import sys
import os
import json
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from audit_proofs import file_sha, parse_proof, AuditInputError   # noqa: E402

MISSING = "[MISSING]"
HUMAN_FIELDS = ("license", "source", "expiry", "note", "channel", "territory")


def _proof_map(proofs_dir):
    out = {}
    for name in sorted(os.listdir(proofs_dir)):
        if name.endswith(".txt"):
            with open(os.path.join(proofs_dir, name), "r", encoding="utf-8") as f:
                out[name[:-4]] = parse_proof(f.read())
    return out


def _existing(merge_path):
    with open(merge_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("items", data if isinstance(data, list) else [])
    return {(it.get("file") or it.get("id") or ""): it for it in items}


def build(assets_dir, proofs_dir, n, merge_path=None):
    for label, p in (("实盘目录", assets_dir), ("凭证目录", proofs_dir)):
        if not os.path.isdir(p):
            raise AuditInputError("%s不存在或不是目录: %s" % (label, p))
    if merge_path and not os.path.isfile(merge_path):
        raise AuditInputError("--merge 指向的台账不存在: %s" % merge_path)

    proofs = _proof_map(proofs_dir)
    old = _existing(merge_path) if merge_path else {}

    items, skipped, filled_from_human = [], [], 0
    for name in sorted(os.listdir(assets_dir)):
        full = os.path.join(assets_dir, name)
        if not os.path.isfile(full):
            skipped.append(name + "/（子目录未收录）")
            continue
        stem = os.path.splitext(name)[0]
        disk = file_sha(full, n)
        proof = proofs.get(stem)
        item = {"id": stem, "file": name, "sha256": disk or MISSING,
                "proof_ref": (stem + ".txt") if proof else MISSING}
        for k in HUMAN_FIELDS:
            item[k] = MISSING

        # 1) 人工已填的值优先——核过授权书的人比凭证文本里的线索权威
        prev = old.get(name) or old.get(stem)
        human_note = ""
        if prev:
            for k in HUMAN_FIELDS + ("proof_ref",):
                v = prev.get(k)
                if v not in (None, "", MISSING):
                    item[k] = v
                    filled_from_human += 1
            if prev.get("note") and prev["note"] != MISSING:
                human_note = str(prev["note"])

        # 2) 凭证只填空位，绝不覆盖人工值；sha256 恒以实盘现算为准
        if proof:
            if item["source"] == MISSING:
                item["source"] = proof.get("source", MISSING)
            if item["license"] == MISSING:
                item["license"] = proof.get("license", MISSING)
            p_sha = (proof.get("sha16") or "")[:n]
            if not p_sha:
                item["note"] = "凭证无指纹：回原始授权页补记 sha16"
            elif disk and p_sha == disk:
                item["note"] = "凭证指纹与实盘一致"
            else:
                item["note"] = "凭证指纹与实盘不符：确认图是否已换（换图则改凭证，指错图则新建凭证）"
        else:
            item["note"] = "该件无凭证：补授权凭证，或确认后换素材"

        if human_note:
            item["note"] = item["note"] + " ｜ 人工: " + human_note
        items.append(item)

    pending = sorted({k for it in items for k in HUMAN_FIELDS
                      if it.get(k) == MISSING})
    return {"items": items, "pending_fields": pending,
            "skipped": skipped, "kept_human_values": filled_from_human}


def main():
    ap = argparse.ArgumentParser(
        prog="ledger_draft.py",
        description="台账草稿生成器：扫实盘+凭证反推台账初稿，人工项留 [MISSING]。")
    ap.add_argument("--assets", required=True, help="实盘目录")
    ap.add_argument("--proofs", required=True, help="凭证目录（*.txt）")
    ap.add_argument("--out", default=None, metavar="台账草稿.json")
    ap.add_argument("--merge", default=None, metavar="现有台账.json")
    ap.add_argument("--sha-bytes", type=int, default=16)
    args = ap.parse_args()

    try:
        draft = build(args.assets, args.proofs, args.sha_bytes, args.merge)
    except AuditInputError as e:
        print("预检 FAIL — %s" % e.msg)
        sys.exit(2)
    except ValueError as e:
        print("预检 FAIL — --merge 台账不是合法 JSON: %s" % e)
        sys.exit(2)

    text = json.dumps(draft, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="") as f:
            f.write(text + "\n")
        print("台账草稿已落盘: %s" % args.out)
    else:
        sys.stdout.write(text + "\n")

    ok_fp = sum(1 for it in draft["items"] if it["note"] == "凭证指纹与实盘一致")
    bad_fp = sum(1 for it in draft["items"] if "不符" in it["note"])
    no_proof = sum(1 for it in draft["items"] if it["proof_ref"] == MISSING)
    print("共 %d 件：指纹一致 %d / 指纹不符 %d / 无凭证 %d"
          % (len(draft["items"]), ok_fp, bad_fp, no_proof))
    if draft["pending_fields"]:
        print("待人工补: " + " / ".join(draft["pending_fields"]))
    if draft["skipped"]:
        print("未收录 %d 项：%s" % (len(draft["skipped"]), draft["skipped"][:5]))
    if args.merge:
        print("沿用人工已填值 %d 处（--merge 只填空，不覆盖人工值）"
              % draft["kept_human_values"])
    sys.exit(0)


if __name__ == "__main__":
    main()

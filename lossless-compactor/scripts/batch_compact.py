#!/usr/bin/env python3
"""批量紧凑化：一次压一批数据件，逐件过三证，汇总报告。

用法:
    python batch_compact.py DIR [DIR|FILE...] [--mode auto] [--backup]
                           [--ledger LEDGER.json] [--max-mb 256]

单件保险与 compact.py 完全同源（复用 compact_body + three_proofs）：
产物先写临时文件跑三证，全绿才落盘，任何 FAIL 该件原样不动；
有失败件不中断批次，其余照压——收官报告里逐件列状态。

--ledger: 批前自动 capture 基线、批后记录新状态，台账里每件留下
          动前动后两代记录（与 baseline.py 的台账格式兼容）。

退出码: 0 = 全部落盘且三证全绿；1 = 有失败/跳过件（已逐件列出）；
        2 = 用法/读取错误。
"""
import sys
import os
import json
import argparse
import time
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_compact import (split_prefix, read_text, InputError,      # noqa: E402
                            three_proofs, sha16)
from compact import compact_body  # noqa: E402

DATA_EXTS = (".json", ".js")


def collect_files(paths, max_bytes):
    """把目录/文件参数展开成待压数据件清单（.json/.js）。"""
    out = []
    for p in paths:
        if os.path.isfile(p):
            out.append(p)
        elif os.path.isdir(p):
            for name in sorted(os.listdir(p)):
                fp = os.path.join(p, name)
                if os.path.isfile(fp) and os.path.splitext(name)[1].lower() in DATA_EXTS \
                        and not name.endswith(".bak") and ".compact-tmp" not in name:
                    out.append(fp)
        else:
            raise InputError("路径不存在: %s" % p, 2)
    seen, uniq = set(), []
    for f in out:
        rl = os.path.realpath(f)
        if rl not in seen:
            seen.add(rl)
            uniq.append(f)
    return uniq


def compact_one(src, mode, backup, max_bytes):
    """单件紧凑化，返回 (ok, mode_used, saved_bytes, msg)。不绿不落盘。"""
    try:
        raw, _notes = read_text(src, max_bytes)
    except InputError as e:
        return False, None, 0, str(e)
    if backup:
        with open(src, "rb") as f_in:
            with open(src + ".bak", "wb") as f_out:
                f_out.write(f_in.read())
    head, body, tail = split_prefix(raw)
    candidates = []
    if mode in ("parse", "auto"):
        candidates.append("parse")
    if mode in ("lex", "auto"):
        candidates.append("lex")
    tmp_fd, tmp_path = tempfile.mkstemp(
        dir=os.path.dirname(os.path.abspath(src)) or ".", suffix=".compact-tmp")
    os.close(tmp_fd)
    try:
        for i, cand in enumerate(candidates):
            try:
                body_out = compact_body(body, cand)
            except json.JSONDecodeError as e:
                return False, None, 0, "JSON 非法: %s（第 %d 行第 %d 列）" % (e.msg, e.lineno, e.colno)
            product = head + body_out + tail
            with open(tmp_path, "w", encoding="utf-8", newline="") as f:
                f.write(product)
            ok, _code, _report = three_proofs(src, tmp_path, max_bytes)
            if ok:
                new_b = len(product.encode("utf-8"))
                with open(src, "w", encoding="utf-8", newline="") as f:
                    f.write(product)
                return True, cand, len(raw.encode("utf-8")) - new_b, "三证全绿"
            if i < len(candidates) - 1:
                continue
            return False, None, 0, "所有候选模式三证不绿，未落盘"
        return False, None, 0, "无候选模式（--mode 参数异常）"
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def main():
    ap = argparse.ArgumentParser(
        prog="batch_compact.py",
        description="批量紧凑化：逐件三证不绿不落盘，收官汇总。")
    ap.add_argument("paths", nargs="+", help="目录或数据件")
    ap.add_argument("--mode", choices=("auto", "parse", "lex"), default="auto")
    ap.add_argument("--backup", action="store_true", help="每件动手前存 <file>.bak")
    ap.add_argument("--ledger", help="基线台账 JSON（批前批后各记一代）")
    ap.add_argument("--max-mb", type=float, default=256.0)
    args = ap.parse_args()
    max_bytes = max(1, int(args.max_mb * 1024 * 1024))

    try:
        files = collect_files(args.paths, max_bytes)
    except InputError as e:
        print("收集待压件 FAIL — %s" % e)
        sys.exit(e.code)
    if not files:
        print("未收集到任何 .json/.js 数据件。")
        sys.exit(2)

    ledger_records = {}
    if args.ledger:
        ledger_records = {"before": {}, "after": {}}

    print("== 批量紧凑化：%d 件，模式 %s ==" % (len(files), args.mode))
    ok_n, fail_n, total_saved = 0, 0, 0
    for src in files:
        if args.ledger:
            try:
                ledger_records["before"][os.path.abspath(src)] = {
                    "file": os.path.abspath(src),
                    "bytes": os.path.getsize(src), "sha16": sha16(src),
                    "captured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "stage": "before-batch"}
            except OSError:
                pass
        ok, used, saved, msg = compact_one(src, args.mode, args.backup, max_bytes)
        mark = "落盘" if ok else "跳过"
        print("[%s] %s  %s" % (mark, src,
                               "%s 模式省 %s B（%s）" % (used, f"{saved:,}", msg)
                               if ok else msg))
        if ok:
            ok_n += 1
            total_saved += saved
        else:
            fail_n += 1
        if args.ledger:
            try:
                ledger_records["after"][os.path.abspath(src)] = {
                    "file": os.path.abspath(src),
                    "bytes": os.path.getsize(src), "sha16": sha16(src),
                    "captured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "stage": "after-batch", "compact_mode": used if ok else None}
            except OSError:
                pass

    print("== 收官：落盘 %d / 跳过 %d，共省 %s B =="
          % (ok_n, fail_n, f"{total_saved:,}"))
    if args.ledger:
        merged = []
        for stage, recs in ledger_records.items():
            for rec in recs.values():
                merged.append(rec)
        with open(args.ledger, "w", encoding="utf-8") as f:
            json.dump(sorted(merged, key=lambda e: (e.get("stage", ""), e.get("file", ""))),
                      f, ensure_ascii=False, indent=2)
        print("台账已更新: %s（%d 条，动前动后各一代）" % (args.ledger, len(merged)))
    sys.exit(0 if fail_n == 0 else 1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""基线台账：动手前把字节/sha16/数据条数落盘留痕——SKILL.md 说的"三数只是
动前基线"，以前靠口头，现在落成机器台账，交接时有据可查。

用法:
    python baseline.py capture FILE... [--ledger LEDGER.json]
    python baseline.py compare LEDGER.json            # 现盘 vs 台账，报漂移

capture 记录: 路径 / 字节数 / sha16 / 数据条数（顶层数组长度或对象键数）/ 时间戳。
compare 重算: 同路径现盘三数与台账逐项比对——
    sha16 变了 = 文件动过（压缩改版或被偷改，结合 verify_compact 判性质）；
    字节变了但 sha16 没变不可能（sha16 变必含字节层差异，两者皆报是为了交接口径）。

台账格式: JSON 列表，同路径覆盖旧记录。
退出码: 0 = capture 成功 / compare 全对上；1 = compare 发现有文件漂移；
        2 = 用法/读取错误。
"""
import sys
import os
import json
import hashlib
import argparse
import time

MAX_MB_DEFAULT = 256.0


class InputError(Exception):
    def __init__(self, msg, code):
        super().__init__(msg)
        self.code = code


def read_bytes(path, max_bytes):
    if not os.path.isfile(path):
        raise InputError("文件不存在: %s" % path, 2)
    size = os.path.getsize(path)
    if size > max_bytes:
        raise InputError("文件 %s B 超过容量上限 %s B" % (f"{size:,}", f"{max_bytes:,}"), 2)
    with open(path, "rb") as f:
        return f.read()


def data_items(raw_bytes):
    """数据条数：顶层数组长度或对象键数；解析不了记 0（不拦台账）。"""
    text = raw_bytes.decode("utf-8", errors="replace")
    s = text.lstrip()
    for prefix in ("module.exports=", "module.exports =",
                   "exports.default=", "exports.default ="):
        if s.startswith(prefix):
            s = s[len(prefix):].lstrip()
            break
    if s.endswith(";"):
        s = s[:-1].rstrip()
    try:
        data = json.loads(s)
        if isinstance(data, list):
            return len(data)
        if isinstance(data, dict):
            return len(data)
    except json.JSONDecodeError:
        pass
    return 0


def make_record(path, max_bytes):
    raw = read_bytes(path, max_bytes)
    return {
        "file": os.path.abspath(path),
        "bytes": len(raw),
        "sha16": hashlib.sha256(raw).hexdigest()[:16],
        "items": data_items(raw),
        "captured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "skill_version": "2.3.0",
    }


def load_ledger(path):
    if not os.path.isfile(path):
        raise InputError("台账不存在: %s" % path, 2)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        raise InputError("台账读不了: %s" % e, 2)
    if not isinstance(data, list):
        raise InputError("台账格式不对（应为 JSON 列表）", 2)
    return data


def main():
    ap = argparse.ArgumentParser(
        prog="baseline.py",
        description="基线台账：动手前三数落盘，交接对账有据可查。")
    sub = ap.add_subparsers(dest="cmd", required=True)

    ap_cap = sub.add_parser("capture", help="记录基线到台账")
    ap_cap.add_argument("files", nargs="+")
    ap_cap.add_argument("--ledger", required=True, help="台账 JSON 路径")
    ap_cap.add_argument("--max-mb", type=float, default=MAX_MB_DEFAULT)

    ap_cmp = sub.add_parser("compare", help="现盘与台账对账")
    ap_cmp.add_argument("ledger", help="台账 JSON 路径")
    ap_cmp.add_argument("--max-mb", type=float, default=MAX_MB_DEFAULT)

    args = ap.parse_args()
    max_bytes = max(1, int(args.max_mb * 1024 * 1024))

    if args.cmd == "capture":
        ledger = []
        if os.path.isfile(args.ledger):
            try:
                with open(args.ledger, "r", encoding="utf-8") as f:
                    ledger = json.load(f)
                if not isinstance(ledger, list):
                    ledger = []
            except (json.JSONDecodeError, OSError):
                print("告警: 旧台账 %s 读不了，按空台账重建" % args.ledger)
                ledger = []
        by_file = {e.get("file"): e for e in ledger if isinstance(e, dict)}
        n_new = 0
        try:
            for p in args.files:
                rec = make_record(p, max_bytes)
                by_file[rec["file"]] = rec
                n_new += 1
                print("[基线] %s  %s B  sha16=%s  条数=%s"
                      % (rec["file"], f"{rec['bytes']:,}", rec["sha16"], rec["items"]))
        except InputError as e:
            print("capture FAIL — %s" % e)
            sys.exit(e.code)
        merged = sorted(by_file.values(), key=lambda e: e.get("file", ""))
        with open(args.ledger, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=2)
        print("台账已更新: %s（本次 %d 条，共 %d 条）" % (args.ledger, n_new, len(merged)))
        sys.exit(0)

    # compare
    try:
        ledger = load_ledger(args.ledger)
    except InputError as e:
        print("compare FAIL — %s" % e)
        sys.exit(e.code)
    drift = 0
    for rec in ledger:
        p = rec.get("file", "")
        try:
            raw = read_bytes(p, max_bytes)
        except InputError as e:
            print("[漂移] %s  现盘读不了: %s" % (p, e))
            drift += 1
            continue
        cur_sha = hashlib.sha256(raw).hexdigest()[:16]
        cur_bytes = len(raw)
        if cur_sha != rec.get("sha16"):
            print("[漂移] %s  sha16 %s → %s（字节 %s → %s，条数 %s → %s）"
                  % (p, rec.get("sha16"), cur_sha,
                     f"{rec.get('bytes', 0):,}", f"{cur_bytes:,}",
                     rec.get("items"), data_items(raw)))
            drift += 1
        else:
            print("[对上] %s  sha16=%s" % (p, cur_sha))
    print("== 台账 %d 条：对上 %d / 漂移 %d =="
          % (len(ledger), len(ledger) - drift, drift))
    sys.exit(1 if drift else 0)


if __name__ == "__main__":
    main()

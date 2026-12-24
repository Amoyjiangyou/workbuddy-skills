#!/usr/bin/env python3
"""标准紧凑化执行器：压完自带三证，证明不绿不落盘。

用法:
    python compact.py IN                        # 紧凑 IN，原地覆盖（先自证后写盘）
    python compact.py IN -o OUT                 # 写到 OUT，IN 不动
    python compact.py IN --mode lex             # 词法模式：字面量零重写
    python compact.py IN --mode parse           # 解析模式：重排最省
    python compact.py IN --mode auto            # 默认：parse 不过证自动降档 lex
    python compact.py IN --backup               # 动手前把原文件存为 IN.bak
    python compact.py IN --max-mb 512           # 调高单文件容量上限

模式:
    parse  json.loads 后紧凑重排。最省体积；代价是数字字面量被归一
           （1.40→1.4、1e3→1000.0）、字符串内 \\uXXXX 转义被还原——
           三证 [2][3] 会抓住这些漂移。
    lex    词法级剥空白：只删字符串外的空白，数字与字符串字面量一个
           字节都不动。略大，但字面量保真——含 1.40/1e3/重复键的文件
           靠它才能压。
    auto   先试 parse，三证不绿自动降档 lex（默认）。两种都试过仍不绿
           就不落盘，原文件一个字节都不动。

产物形态: 原样保留 module.exports / exports.default 声明与结尾分号，
          只紧凑数据体——压完的 .js 还能 require，压完的 .json 还是合法 JSON。

安全性: 产物先写临时文件、跑三证，全绿才覆盖目标；任何 FAIL 都不落盘。
        退出码: 0 = 已落盘且三证全绿；1 = 无法无损紧凑（未写盘）；
                2 = 用法/读取错误。
"""
import sys
import os
import json
import argparse
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_compact import (split_prefix, strip_ws_outside_strings,   # noqa: E402
                            read_text, InputError, three_proofs)


def compact_body(body: str, mode: str) -> str:
    """只紧凑数据体。parse 走语义重排，lex 走词法剥空白。"""
    if mode == "lex":
        return strip_ws_outside_strings(body)
    return json.dumps(json.loads(body), ensure_ascii=False, separators=(",", ":"))


def main():
    ap = argparse.ArgumentParser(
        prog="compact.py",
        description="标准紧凑化执行器：压完自带三证，证明不绿不落盘。")
    ap.add_argument("src", help="要紧凑的数据件（.js/.json）")
    ap.add_argument("-o", "--out", help="输出路径（缺省原地覆盖 src）")
    ap.add_argument("--mode", choices=("auto", "parse", "lex"), default="auto",
                    help="parse=重排最省；lex=字面量零重写；auto=parse 不过证自动降 lex（默认）")
    ap.add_argument("--backup", action="store_true",
                    help="动手前把原文件复制为 <src>.bak")
    ap.add_argument("--max-mb", type=float, default=256.0,
                    help="单文件容量上限 MB（默认 256）")
    args = ap.parse_args()

    src = args.src
    if not os.path.isfile(src):
        print("文件不存在: %s" % src)
        sys.exit(2)
    max_bytes = max(1, int(args.max_mb * 1024 * 1024))
    if os.path.getsize(src) > max_bytes:
        print("文件超过容量上限 %s B：先拆分，或显式调高 --max-mb。" % f"{max_bytes:,}")
        sys.exit(2)

    try:
        raw, notes = read_text(src, max_bytes)
    except InputError as e:
        print("预检 FAIL — %s" % e)
        sys.exit(e.code)
    for m in notes:
        print("预检: %s" % m)

    head, body, tail = split_prefix(raw)

    if args.backup:
        bak = src + ".bak"
        with open(src, "rb") as f_in, open(bak, "wb") as f_out:
            f_out.write(f_in.read())
        print("备份: %s" % bak)

    out_path = args.out or src
    candidates = []
    if args.mode in ("parse", "auto"):
        candidates.append("parse")
    if args.mode in ("lex", "auto"):
        candidates.append("lex")

    tmp_fd, tmp_path = tempfile.mkstemp(
        dir=os.path.dirname(os.path.abspath(out_path)) or ".",
        suffix=".compact-tmp")
    os.close(tmp_fd)
    try:
        chosen = None
        for i, mode in enumerate(candidates):
            try:
                body_out = compact_body(body, mode)
            except json.JSONDecodeError as e:
                print("预检 FAIL — JSON 非法: %s（第 %d 行第 %d 列），未写盘。"
                      % (e.msg, e.lineno, e.colno))
                sys.exit(1)
            product = head + body_out + tail
            with open(tmp_path, "w", encoding="utf-8", newline="") as f:
                f.write(product)
            ok, _code, report = three_proofs(src, tmp_path, max_bytes)
            print("== 候选模式 %s：三证 ==" % mode)
            print(report, end="")
            if ok:
                chosen = (mode, product)
                break
            if i < len(candidates) - 1:
                print("    %s 模式三证不绿，降档 %s 重试。"
                      % (mode, candidates[i + 1]))
        if not chosen:
            print("结论: 所有候选模式都无法无损紧凑，未写盘，原文件一个字节未动。")
            sys.exit(1)

        mode, product = chosen
        old_b = os.path.getsize(src)  # 必须在覆盖写盘前读，否则读到的是压完的（真实样本回归抓到的 bug）
        with open(out_path, "w", encoding="utf-8", newline="") as f:
            f.write(product)
        new_b = len(product.encode("utf-8"))
        print("结论: %s 模式已落盘 %s，省 %s B（%s → %s）。三证全绿，产物可复现。"
              % (mode, out_path, f"{old_b - new_b:,}", f"{old_b:,}", f"{new_b:,}"))
        sys.exit(0)
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


if __name__ == "__main__":
    main()

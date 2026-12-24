#!/usr/bin/env python3
"""两向重放：证明一次紧凑化不但无损，还能被完整复现。

用法:
    python roundtrip.py OLD_FILE NEW_FILE [--mode parse|lex]   # 两向都对得上才算过
    python roundtrip.py OLD_FILE [--mode parse|lex]            # 只做正向重放 + 幂等自检

SKILL.md 说过：单向的"通过"只是没朝那个方向看。这里把两个方向都跑死：

  正向重放  以 OLD 的数据为源重新紧凑化 → 必须逐字节复现 NEW（整份文件，
            含 module.exports 前缀与结尾分号——重放连前缀都装得回去才算真复现）。
            复现不了，说明 NEW 里混了数据之外的东西（手工改过的键、
            别的生成器产物、压缩时顺手排过序、丢了前缀声明）。
  反向幂等  以 NEW 的数据为源再紧凑化一次 → 必须逐字节等于 NEW 自身。
            紧凑化应该是不动点：压过的东西再压一遍必须一字不差。
            抓"紧凑产物还带着可压空间/隐藏变换"的问题。

退出码: 0 = 两向全过；1 = 任一 FAIL；2 = 用法错误。
"""
import sys
import os
import json
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_compact import split_prefix, strip_ws_outside_strings  # noqa: E402


def compact_text(raw: str, mode: str = "parse") -> str:
    """标准紧凑化（与 compact.py 同一实现）：保留前缀/分号，只紧凑数据体。"""
    head, body, tail = split_prefix(raw)
    if mode == "lex":
        body_out = strip_ws_outside_strings(body)
    else:
        body_out = json.dumps(json.loads(body), ensure_ascii=False, separators=(",", ":"))
    return head + body_out + tail


def replay(src_path: str, dst_path: str, label: str, mode: str) -> bool:
    """用 src 的数据重放紧凑化，逐字节比对 dst 的完整文件内容。"""
    with open(src_path, "r", encoding="utf-8") as f:
        src_raw = f.read()
    with open(dst_path, "r", encoding="utf-8") as f:
        dst_raw = f.read()
    replayed = compact_text(src_raw, mode)
    ok = replayed == dst_raw
    print("[%s] %s -> %s 逐字节复现: %s" % (label, os.path.basename(src_path),
                                            os.path.basename(dst_path),
                                            "PASS" if ok else "FAIL"))
    if not ok:
        a, b = replayed, dst_raw
        i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y),
                 min(len(a), len(b)))
        print("    首差 @%d" % i)
        print("    重放=%r" % a[max(0, i - 40):i + 40])
        print("    现盘=%r" % b[max(0, i - 40):i + 40])
        if len(a) != len(b):
            print("    长度差: 重放 %d B vs 现盘 %d B" % (len(a), len(b)))
        if i < len(b) and "module.exports" in b[:max(1, i + 1)] and "module.exports" not in a[:max(1, i + 1)]:
            print("    疑点: NEW 带前缀声明而重放没有——产物形态不一致，先查前缀处理。")
    return ok


def main():
    ap = argparse.ArgumentParser(
        prog="roundtrip.py",
        description="两向重放：证明紧凑化无损且可完整复现。")
    ap.add_argument("old", help="压缩前的基线文件")
    ap.add_argument("new", nargs="?", help="压缩后的产物文件（缺省只做幂等自检）")
    ap.add_argument("--mode", choices=("parse", "lex"), default="parse",
                    help="重放用的紧凑化模式（与 compact.py 的模式口径一致）")
    args = ap.parse_args()
    old_path = args.old
    if not os.path.isfile(old_path):
        print("文件不存在: %s" % old_path)
        sys.exit(2)
    mode = args.mode
    if args.new is None:
        print("== 幂等自检（无 NEW）==")
        with open(old_path, "r", encoding="utf-8") as f:
            raw = f.read()
        once = compact_text(raw, mode)
        twice = compact_text(once, mode)
        ok1 = once == twice
        print("[幂等] 紧凑一次 == 紧凑两次: %s" % ("PASS" if ok1 else "FAIL"))
        if not ok1:
            print("    紧凑化不是不动点，产物还能再压或含隐藏变换。")
        print("结论: %s。" % ("重放通过" if ok1 else "重放 FAIL，立即回滚"))
        sys.exit(0 if ok1 else 1)

    new_path = args.new
    if not os.path.isfile(new_path):
        print("文件不存在: %s" % new_path)
        sys.exit(2)

    print("== 正向重放（模式 %s）==" % mode)
    fwd = replay(old_path, new_path, "正向", mode)
    print("== 反向幂等 ==")
    with open(new_path, "r", encoding="utf-8") as f:
        new_raw = f.read()
    self_ok = compact_text(new_raw, mode) == new_raw
    print("[幂等] NEW 再压一次 == NEW 本身: %s" % ("PASS" if self_ok else "FAIL"))
    if not self_ok:
        print("    NEW 不是紧凑不动点：里面还有可压空间或隐藏变换。")

    print("结论: %s。" % ("两向全过，紧凑化可复现、无损、幂等"
                          if fwd and self_ok else "存在 FAIL，立即回滚，不得继续"))
    sys.exit(0 if (fwd and self_ok) else 1)


if __name__ == "__main__":
    main()

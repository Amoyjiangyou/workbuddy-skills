#!/usr/bin/env python3
"""三证重放验证器：证明一次 JSON/JS 紧凑化是无损的。

用法:
    python verify_compact.py OLD_FILE NEW_FILE [--max-mb 256]

预检 [0]: 文件存在、可读、容量守卫、BOM 自动剥离、JSON 合法性、重复键告警。
          输入本身有问题时不出三证，直接给结论——不甩 traceback。

三证:
    [1] deep equal            —— 规范化后数据语义完全相等
    [2] 剥字符串外空白逐字节  —— 除字符串字面量外的空白外，字节序列一致
    [3] 数字 token 多重集     —— 字符串外的数字字面量多重集一致（抓 1.40→1.4）

退出码: 0 = 三证全过；1 = 预检失败（JSON 非法）或任一证 FAIL（调用方应立即回滚）；
        2 = 用法/读取错误（参数缺失、文件不存在、编码不识别、超过容量上限）。
"""
import sys
import os
import json
import re
import hashlib
import argparse
from collections import Counter

MAX_MB_DEFAULT = 256.0


class InputError(Exception):
    """输入层错误。code: 1 = 数据非法；2 = 读取/用法层错误。"""

    def __init__(self, msg, code):
        super().__init__(msg)
        self.code = code


# ---------------------------------------------------------------- 前缀切分

def split_prefix(text):
    """切成 (head, body, tail)，满足 text == head + body + tail。

    head: 前导空白 + module.exports = / exports.default = 声明（压完要原样装回去，
          否则 .js 数据件丢了声明，require 直接崩）
    body: 纯 JSON 部分
    tail: 结尾分号 + 尾随空白（原样保留）
    """
    head = ""
    body = text
    st = body.lstrip()
    if st != body:
        head += body[:len(body) - len(st)]
        body = st
    for prefix in ("module.exports =", "module.exports=",
                   "exports.default =", "exports.default="):
        if body.startswith(prefix):
            head += prefix
            rest = body[len(prefix):]
            lead = rest[:len(rest) - len(rest.lstrip())]
            head += lead
            body = rest.lstrip()
            break
    tail = ""
    st = body.rstrip()
    if st != body:
        tail += body[len(st):]
        body = st
    if body.endswith(";"):
        body = body[:-1]
        st2 = body.rstrip()
        tail = body[len(st2):] + ";" + tail
        body = st2
    return head, body, tail


def strip_prefix(text):
    """兼容旧接口：只返回纯 JSON body。"""
    return split_prefix(text)[1]


# ---------------------------------------------------------------- 读取与解析

def read_text(path, max_bytes):
    """读文件并预检：存在性、容量、BOM、编码。返回 (text, notes)。"""
    if not os.path.isfile(path):
        raise InputError("文件不存在: %s" % path, 2)
    size = os.path.getsize(path)
    if size > max_bytes:
        raise InputError(
            "文件 %s B 超过容量上限 %s B：本工具全量内存处理，超大件请先拆分，"
            "或显式调高 --max-mb（自担内存风险）" % (f"{size:,}", f"{max_bytes:,}"), 2)
    with open(path, "rb") as f:
        raw = f.read()
    notes = []
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
        notes.append("检测到 UTF-8 BOM，已自动剥离")
    try:
        return raw.decode("utf-8"), notes
    except UnicodeDecodeError as e:
        raise InputError("不是合法 UTF-8（%s），请先确认文件编码" % e.reason, 2)


def parse_body(body):
    """解析 JSON body，返回 (data, dups, err)。

    重复键在 JSON 语义里合法，但 parse 模式压缩会静默丢键——收进 dups 告警，
    提示改走 lex 模式。不静默、不报错，把选择权留给流程。
    """
    dups = []

    def hook(pairs):
        seen = set()
        for k, _v in pairs:
            if k in seen and k not in dups:
                dups.append(k)
            seen.add(k)
        return dict(pairs)

    try:
        return json.loads(body, object_pairs_hook=hook), dups, None
    except json.JSONDecodeError as e:
        return None, dups, "JSON 非法: %s（第 %d 行第 %d 列）" % (e.msg, e.lineno, e.colno)


# ---------------------------------------------------------------- 三证核心

def canonical(obj) -> str:
    """规范化序列化：排序键、紧凑、保留中文，用于语义相等比对。"""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def strip_ws_outside_strings(raw: str) -> str:
    """去掉字符串字面量之外的所有空白字符，保留字符串内部空白原样。"""
    out = []
    in_str = False
    escaped = False
    for ch in raw:
        if in_str:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
                out.append(ch)
            elif ch in " \t\r\n":
                continue
            else:
                out.append(ch)
    return "".join(out)


NUM_RE = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")


def number_tokens(raw: str) -> Counter:
    """提取字符串字面量之外的数字 token 多重集。"""
    tokens = []
    in_str = False
    escaped = False
    buf = []
    for ch in raw:
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch.isdigit() or ch in "-+.eE":
            buf.append(ch)
        else:
            if buf:
                tokens.extend(NUM_RE.findall("".join(buf)))
                buf = []
    if buf:
        tokens.extend(NUM_RE.findall("".join(buf)))
    return Counter(tokens)


def sha16(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:16]


def _run_checks(old_path, new_path, max_bytes):
    """预检 + 三证主体。返回 (ok, exit_code)。"""
    try:
        old_raw, n1 = read_text(old_path, max_bytes)
        new_raw, n2 = read_text(new_path, max_bytes)
    except InputError as e:
        print("[0] 预检: FAIL — %s" % e)
        print("结论: 输入读不了，三证未执行。")
        return False, e.code

    old_data, old_dups, old_err = parse_body(strip_prefix(old_raw))
    new_data, new_dups, new_err = parse_body(strip_prefix(new_raw))
    err = old_err or new_err
    if err:
        print("[0] 预检: FAIL — %s" % err)
        print("结论: 输入不是合法 JSON，三证未执行，先修数据。")
        return False, 1

    notes = (["%s: %s" % (os.path.basename(old_path), m) for m in n1]
             + ["%s: %s" % (os.path.basename(new_path), m) for m in n2])
    print("[0] 预检: OK%s" % ("（%s）" % "；".join(notes) if notes else ""))
    for label, dups in (("OLD", old_dups), ("NEW", new_dups)):
        if dups:
            print("    告警: %s 存在重复键 %s —— parse 模式压缩会丢键，"
                  "改用 lex 模式（compact.py --mode lex）" % (label, dups))

    # [1] deep equal
    eq = canonical(old_data) == canonical(new_data)
    print("[1] deep equal            : %s" % ("PASS" if eq else "FAIL"))

    # [2] 剥字符串外空白逐字节比对
    a = strip_ws_outside_strings(strip_prefix(old_raw))
    b = strip_ws_outside_strings(strip_prefix(new_raw))
    byte_eq = a == b
    print("[2] 剥字符串外空白逐字节  : %s" % ("PASS" if byte_eq else "FAIL"))
    if not byte_eq:
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                print("    首差 @%d: OLD=%r NEW=%r" % (i, x, y))
                print("    上下文 OLD=%r" % a[max(0, i - 40):i + 40])
                print("    上下文 NEW=%r" % b[max(0, i - 40):i + 40])
                break

    # [3] 数字 token 多重集
    ta = number_tokens(strip_prefix(old_raw))
    tb = number_tokens(strip_prefix(new_raw))
    num_eq = ta == tb
    print("[3] 数字 token 多重集     : %s (digits=%d)" % ("PASS" if num_eq else "FAIL", sum(ta.values())))
    if not num_eq:
        print("    OLD 独有:", dict(ta - tb))
        print("    NEW 独有:", dict(tb - ta))

    old_size = os.path.getsize(old_path)
    new_size = os.path.getsize(new_path)
    print("OLD %s B  NEW %s B  省 %s B" % (f"{old_size:,}", f"{new_size:,}", f"{old_size - new_size:,}"))
    print("sha16 OLD=%s  NEW=%s" % (sha16(old_path), sha16(new_path)))

    if eq and byte_eq and num_eq:
        print("结论: 三证全过，紧凑化无损。")
        return True, 0
    print("结论: 存在 FAIL，立即回滚，不得继续。")
    return False, 1


def three_proofs(old_path, new_path, max_bytes=None):
    """供 compact.py 复用：对两份文件跑预检+三证，返回 (ok, exit_code, report)。"""
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ok, code = _run_checks(old_path, new_path,
                               max_bytes or int(MAX_MB_DEFAULT * 1024 * 1024))
    return ok, code, buf.getvalue()


def main():
    ap = argparse.ArgumentParser(
        prog="verify_compact.py",
        description="三证重放验证器：证明一次 JSON/JS 紧凑化无损。")
    ap.add_argument("old", help="压缩前的基线文件")
    ap.add_argument("new", help="压缩后的产物文件")
    ap.add_argument("--max-mb", type=float, default=MAX_MB_DEFAULT,
                    help="单文件容量上限 MB（默认 256）")
    args = ap.parse_args()
    _ok, code = _run_checks(args.old, args.new,
                            max(1, int(args.max_mb * 1024 * 1024)))
    sys.exit(code)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_regression.py —— spec 驱动的一键回归 harness（纯标准库，零第三方依赖）。

职责：读取用例库 spec（JSON），逐用例独立沙箱执行，产出 PASS/FAIL/SKIP 报告与
机读 JSON。用例分四组判据组织（A 核心正向 / B 闸门负向 / C 破坏性负向 /
D 包级一致性），破坏性用例默认跳过，须显式 --with-destructive。

纪律（沿自查证过的教训，机制内建、不依赖口头约定）：
  - 每用例独立临时沙箱，夹具自建自删，退出前清理，不留垃圾在工作区；
  - 子进程崩溃（Traceback）比非零退出更严重，输出禁词一律判 FAIL；
  - 用法/规格错误退出 2，不裸抛 traceback，给人能读的错误行；
  - 同输入同输出：不取当前时间进判据，报告可复现。

退出码：0 = 全部通过（SKIP 不算失败）；1 = 存在 FAIL；2 = 用法或规格错误。
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HARNESS_VERSION = "1.0.0"
CASE_TIMEOUT = 120  # 单用例秒数上限，防挂起拖死整批
ASSERT_TYPES = ("exists", "absent", "contains", "json_eq")
REQUIRED_CASE_FIELDS = ("id", "cmd", "desc")


def fail(msg):
    """职责：可读用法/规格错误输出。副作用：打印一行并退出 2，不裸抛。"""
    print("SPEC-ERROR  " + msg)
    return 2


def load_spec(path):
    """职责：读入并校验 spec。返回：(spec dict 或 None, 错误消息或 None)。"""
    p = Path(path)
    if not p.is_file():
        return None, "spec 不存在: %s" % p
    try:
        spec = json.loads(p.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        return None, "spec 不是合法 JSON: %s" % exc
    if not isinstance(spec, dict) or not isinstance(spec.get("cases"), list) \
            or not spec["cases"]:
        return None, 'spec 缺少非空数组字段 "cases"'
    seen = set()
    for i, case in enumerate(spec["cases"]):
        if not isinstance(case, dict):
            return None, "cases[%d] 不是对象" % i
        for f in REQUIRED_CASE_FIELDS:
            if not case.get(f):
                return None, 'cases[%d] 缺必填字段 "%s"' % (i, f)
        cid = case["id"]
        if cid in seen:
            return None, "用例 id 重复: %s" % cid
        seen.add(cid)
        for a in case.get("asserts", []) or []:
            if a.get("type") not in ASSERT_TYPES:
                return None, '用例 %s 的 assert.type 非法: %r（可用 %s）' % (
                    cid, a.get("type"), ",".join(ASSERT_TYPES))
        for fx in case.get("fixtures", []) or []:
            if not fx.get("path"):
                return None, "用例 %s 的 fixture 缺 path" % cid
            if ("content" not in fx) == ("from" not in fx):
                return None, ('用例 %s 的 fixture 必须且只能给 content 或 from 其一: %s'
                              % (cid, fx.get("path")))
        cmd = case["cmd"]
        if not isinstance(cmd, list) or not cmd:
            return None, "用例 %s 的 cmd 必须是非空数组" % cid
    return spec, None


def write_fixtures(case, sandbox, spec_dir):
    """职责：把夹具写入沙箱。返回：None。副作用：创建沙箱内文件与目录。

    夹具两种来源：`content` 直接写文本；`from` 从 spec 所在目录复制文件
    （被测脚本/数据随 spec 走，不依赖工作区当前目录）。"""
    for fx in case.get("fixtures", []) or []:
        fp = sandbox / fx["path"]
        fp.parent.mkdir(parents=True, exist_ok=True)
        if "from" in fx:
            src = spec_dir / fx["from"]
            if not src.is_file():
                raise RuntimeError("夹具来源不存在: %s" % src)
            shutil.copyfile(src, fp)
        else:
            fp.write_text(fx.get("content", ""), encoding="utf-8")


def resolve_cmd(case):
    """职责：把 ${PY} 占位符替换为当前解释器。返回：可执行 argv。"""
    return [sys.executable if tok == "${PY}" else tok for tok in case["cmd"]]


def json_walk(obj, dotted):
    """职责：按 a.b.c 点路径取值。返回：(找到与否, 值)。副作用：无。"""
    cur = obj
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def eval_assert(a, sandbox):
    """职责：判定单条产物断言。返回：(ok, 明细)。副作用：无（只读沙箱）。"""
    t = a["type"]
    rp = sandbox / a["path"]
    if t == "exists":
        return rp.is_file(), "存在性" if rp.is_file() else "文件不存在: %s" % a["path"]
    if t == "absent":
        return not rp.exists(), "" if not rp.exists() else "不应存在却存在: %s" % a["path"]
    if not rp.is_file():
        return False, "断言目标文件不存在: %s" % a["path"]
    try:
        text = rp.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        return False, "读断言目标失败: %s" % exc
    if t == "contains":
        return a["text"] in text, "" if a["text"] in text else "未包含: %r" % a["text"]
    if t == "json_eq":
        try:
            data = json.loads(text)
        except ValueError as exc:
            return False, "目标不是合法 JSON: %s" % exc
        found, val = json_walk(data, a["key"])
        if not found:
            return False, "JSON 路径不存在: %s" % a["key"]
        ok = val == a["expect"]
        return ok, "" if ok else "json_eq 不等: %s 期望 %r 实得 %r" % (
            a["key"], a["expect"], val)
    return False, "未知断言类型 %s" % t


def run_case(case, sandbox):
    """职责：执行单用例并做全部判定。返回：(status, detail)。status ∈ PASS/FAIL。"""
    detail_bits = []
    cmd = resolve_cmd(case)
    try:
        p = subprocess.run(cmd, cwd=str(sandbox), capture_output=True,
                           text="utf-8", errors="ignore", timeout=CASE_TIMEOUT)
    except subprocess.TimeoutExpired:
        return "FAIL", "超时 %ds（防挂起上限）" % CASE_TIMEOUT
    except OSError as exc:
        return "FAIL", "子进程启动失败: %s" % exc
    out = (p.stdout or "") + (p.stderr or "")
    expect = case.get("expect_exit", 0)
    if p.returncode != expect:
        lines = [ln for ln in out.strip().splitlines() if ln.strip()]
        tail = lines[-1] if lines else "(无输出)"
        detail_bits.append("退出码期望 %d 实得 %d | 尾行: %s" % (expect, p.returncode, tail))
    for bad in case.get("forbid_out", []) or []:
        if bad in out:
            detail_bits.append("输出含禁词 %r（崩溃/违禁输出比非零更严重）" % bad)
    for need in case.get("require_out", []) or []:
        if need not in out:
            detail_bits.append("输出缺必含词 %r" % need)
    for a in case.get("asserts", []) or []:
        ok, msg = eval_assert(a, sandbox)
        if not ok:
            detail_bits.append("assert[%s %s] %s" % (a["type"], a["path"], msg))
    if detail_bits:
        return "FAIL", " ; ".join(detail_bits)
    return "PASS", ""


def main():
    """职责：CLI 入口与编排。返回：0/1/2。副作用：临时沙箱自建自删。"""
    ap = argparse.ArgumentParser(
        description="spec 驱动一键回归 harness（纯标准库，零 API 调用）")
    ap.add_argument("--spec", required=True, help="用例库 spec（JSON，schema 见 references/spec-schema.md）")
    ap.add_argument("--filter", default="", help="只跑 id 前缀匹配的用例")
    ap.add_argument("--with-destructive", action="store_true",
                    help="追加 destructive:true 的破坏性负向用例（无人值守勿开）")
    ap.add_argument("--json", dest="json_out", default="", help="机读报告输出路径")
    args = ap.parse_args()

    spec, err = load_spec(args.spec)
    if err is not None:
        return fail(err)

    rows = []
    npass = nfail = nskip = 0
    for case in spec["cases"]:
        cid = case["id"]
        if case.get("destructive") and not args.with_destructive:
            rows.append({"id": cid, "desc": case["desc"], "status": "SKIP",
                         "detail": "破坏性用例默认跳过，--with-destructive 开启"})
            nskip += 1
            print("SKIP  %s  %s  | %s" % (cid, case["desc"], rows[-1]["detail"]))
            continue
        if args.filter and not cid.startswith(args.filter):
            continue
        sandbox = Path(tempfile.mkdtemp(prefix="regr_%s_" % cid))
        try:
            try:
                write_fixtures(case, sandbox, Path(args.spec).resolve().parent)
                status, detail = run_case(case, sandbox)
            except RuntimeError as exc:
                status, detail = "FAIL", "夹具准备失败: %s" % exc
        finally:
            shutil.rmtree(sandbox, ignore_errors=True)  # 夹具自建自删
        if status == "PASS":
            npass += 1
        else:
            nfail += 1
        rows.append({"id": cid, "desc": case["desc"], "status": status, "detail": detail})
        print("%-5s %s  %s%s" % (status, cid, case["desc"],
                                 ("  | " + detail) if detail else ""))

    print()
    print("== %s v%s 汇总: PASS=%d FAIL=%d SKIP=%d ==" % (
        spec.get("name", "regression"), HARNESS_VERSION, npass, nfail, nskip))
    if args.json_out:
        report = {"name": spec.get("name", ""), "harness_version": HARNESS_VERSION,
                  "cases": rows,
                  "summary": {"pass": npass, "fail": nfail, "skip": nskip}}
        Path(args.json_out).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("机读报告: %s" % args.json_out)
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())

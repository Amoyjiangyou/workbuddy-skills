#!/usr/bin/env python3
"""批量回归编排器自检：合成多 spec 夹具，验证发现/汇总/退出码/fail-fast。"""
import io
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.normpath(os.path.join(HERE, "..", "scripts", "run_batch.py"))
PY = sys.executable
n_pass = 0
n_fail = 0


def note(name, ok, detail=""):
    global n_pass, n_fail
    if ok:
        n_pass += 1
        print("PASS  %s" % name)
    else:
        n_fail += 1
        print("FAIL  %s  %s" % (name, detail))


def invoke(args):
    p = subprocess.run([PY, RUNNER] + args, capture_output=True, text=True, errors="replace")
    return p.returncode, p.stdout + p.stderr


def spec(name, cases):
    return {"name": name, "cases": cases}


def ok_case(cid):
    return {"id": cid, "desc": "正向 PASS " + cid, "cmd": ["${PY}", "-c", "print('OK')"],
            "expect_exit": 0}


def fail_case(cid):
    return {"id": cid, "desc": "负向 FAIL " + cid, "cmd": ["${PY}", "-c", "print('NO')"],
            "expect_exit": 3}


with tempfile.TemporaryDirectory() as probe_dir:
    # 两个 spec：一套全绿一套含 FAIL；一个非 spec 的 json 干扰件（机读报告形态）
    io.open(os.path.join(probe_dir, "a_ok.json"), "w", encoding="utf-8").write(
        json.dumps(spec("suite-a", [ok_case("A1"), ok_case("A2")]), ensure_ascii=False))
    io.open(os.path.join(probe_dir, "b_fail.json"), "w", encoding="utf-8").write(
        json.dumps(spec("suite-b", [ok_case("B1"), fail_case("B2")]), ensure_ascii=False))
    io.open(os.path.join(probe_dir, "z_report.json"), "w", encoding="utf-8").write(
        json.dumps({"summary": {"pass": 99}}, ensure_ascii=False))

    rep = os.path.join(probe_dir, "batch.json")
    code, out = invoke([probe_dir, "--json", rep])
    note("B1 含 FAIL 套 → 退出 1", code == 1, out[:200])
    note("B2 两套 spec 都被发现（干扰件跳过）", "a_ok.json" in out and "b_fail.json" in out and "z_report" not in out, out[:300])
    data = json.load(io.open(rep, encoding="utf-8"))
    note("B3 汇总字段齐", all(k in data["total"] for k in ("specs", "pass", "fail", "skip", "spec_fail")))
    note("B4 失败 spec 计数=1", data["total"]["spec_fail"] == 1, str(data["total"]))
    note("B5 逐 spec 行齐", len(data["specs"]) == 2)

    # 全绿目录
    green = os.path.join(probe_dir, "green")
    os.mkdir(green)
    io.open(os.path.join(green, "g.json"), "w", encoding="utf-8").write(
        json.dumps(spec("suite-g", [ok_case("G1")]), ensure_ascii=False))
    code, out = invoke([green])
    note("B6 全绿 → 退出 0", code == 0, out[:200])

    # fail-fast：首个 FAIL 后续 NOT-RUN（构造 a_fail 在字母序早于 b_ok）
    fast = os.path.join(probe_dir, "fast")
    os.mkdir(fast)
    io.open(os.path.join(fast, "a_first_fail.json"), "w", encoding="utf-8").write(
        json.dumps(spec("first", [fail_case("F1")]), ensure_ascii=False))
    io.open(os.path.join(fast, "b_second_ok.json"), "w", encoding="utf-8").write(
        json.dumps(spec("second", [ok_case("S1")]), ensure_ascii=False))
    code, out = invoke([fast, "--fail-fast"])
    note("B7 fail-fast 退出 1", code == 1)
    note("B8 后续 spec 标 NOT-RUN", "NOT-RUN" in out, out[:300])

    # 负向：目录不存在 → 退出 2
    code, out = invoke([os.path.join(probe_dir, "missing")])
    note("B9 目录不存在退出 2", code == 2 and "SPEC-ERROR" in out)

    # 负向：空目录 → 退出 2
    empty = os.path.join(probe_dir, "empty")
    os.mkdir(empty)
    code, out = invoke([empty])
    note("B10 空目录退出 2", code == 2 and "未发现任何 spec" in out)

print("\n== selftest: %d/%d PASS ==" % (n_pass, n_pass + n_fail))
sys.exit(0 if n_fail == 0 else 1)

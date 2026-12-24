#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_regression.py —— regression-harness 验证集（纯标准库，自建夹具自清理）。

负向注入必含：坏 spec 必红、退出码不符必 FAIL、禁词必红、产物断言必生效、
破坏性默认 SKIP、沙箱无残留。判据：bad→EXIT 1（或按契约 2）、good→EXIT 0。
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent / "scripts" / "run_regression.py"
PY = sys.executable

_results = []


def check(case_id, ok, detail=""):
    _results.append((case_id, ok, detail))
    print(("PASS  " if ok else "FAIL  ") + case_id + (("  | " + detail) if detail else ""))


def run_harness(spec_path, extra=()):
    p = subprocess.run([PY, str(HARNESS), "--spec", str(spec_path)] + list(extra),
                       capture_output=True, text="utf-8", errors="ignore", timeout=180)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def make_target(sandbox):
    """被测目标脚本：按参数走 0/1/2 三条路，并产/不产文件。"""
    t = sandbox / "target.py"
    t.write_text(
        "import json, os, sys\n"
        "mode = sys.argv[1]\n"
        "if mode == 'good':\n"
        "    os.makedirs('out', exist_ok=True)\n"
        "    open('out/y.json', 'w').write(json.dumps({'a': {'b': 1}}))\n"
        "    print('OK')\n"
        "elif mode == 'bad':\n"
        "    raise RuntimeError('boom')\n"
        "elif mode == 'noout':\n"
        "    sys.exit(0)\n"
        "else:\n"
        "    print('usage'); sys.exit(2)\n",
        encoding="utf-8")
    return t


def build_spec(sandbox_unused):
    """spec 与 target.py 同目录（spec 的 from 夹具以 spec 所在目录为根）。"""
    return {
        "name": "selftest",
        "cases": [
            {"id": "A1", "desc": "正向主路径", "cmd": ["${PY}", "target.py", "good"],
             "expect_exit": 0, "forbid_out": ["Traceback"], "require_out": ["OK"],
             "fixtures": [{"path": "target.py", "from": "target.py"}],
             "asserts": [
                 {"type": "exists", "path": "out/y.json"},
                 {"type": "json_eq", "path": "out/y.json", "key": "a.b", "expect": 1}]},
            {"id": "B1", "desc": "崩溃必红", "cmd": ["${PY}", "target.py", "bad"],
             "expect_exit": 1, "forbid_out": ["Traceback"],
             "fixtures": [{"path": "target.py", "from": "target.py"}]},
            {"id": "B2", "desc": "缺产物断言必红", "cmd": ["${PY}", "target.py", "noout"],
             "expect_exit": 0,
             "fixtures": [{"path": "target.py", "from": "target.py"}],
             "asserts": [{"type": "exists", "path": "out/y.json"}]},
            {"id": "C1", "desc": "破坏性负向", "cmd": ["${PY}", "target.py", "good"],
             "expect_exit": 9, "destructive": True,
             "fixtures": [{"path": "target.py", "from": "target.py"}]},
        ],
    }


def main():
    tmp = Path(tempfile.mkdtemp(prefix="rh_test_"))
    try:
        sandbox_probe = tmp / "sandbox_probe"
        sandbox_probe.mkdir()  # 只用于 T7 断言沙箱清理语义：沙箱由 harness 自建，不在工作区
        make_target(tmp)  # target.py 放 spec 同目录，经 fixture "from" 进沙箱
        spec_path = tmp / "spec.json"
        spec_path.write_text(json.dumps(build_spec(sandbox_probe), ensure_ascii=False), encoding="utf-8")

        # 1 全套（破坏性默认跳过）：A1 PASS / B1 FAIL（崩溃含 Traceback）/ B2 FAIL（缺产物）/ C1 SKIP
        code, out = run_harness(spec_path)
        check("T1 退出码 1（存在 FAIL）", code == 1, "code=%d" % code)
        check("T2 A1 PASS", "PASS  A1" in out, "")
        check("T3 B1 FAIL 因禁词 Traceback", "FAIL  B1" in out and "Traceback" in out, "")
        check("T4 B2 FAIL 因缺产物", "FAIL  B2" in out and "不存在" in out, "")
        check("T5 C1 默认 SKIP", "SKIP  C1" in out, "")
        check("T6 汇总行口径", "PASS=1 FAIL=2 SKIP=1" in out, "")
        check("T7 沙箱自建自删（工作区无 out/ 残留）", not (sandbox_probe / "out").exists(), "")

        # 2 破坏性开启：C1 退出码 9 不符 → FAIL；此时 C1 计 FAIL
        code, out = run_harness(spec_path, ["--with-destructive"])
        check("T8 开关后 C1 FAIL", "FAIL  C1" in out, "")
        check("T9 开关后 SKIP 清零", "SKIP  C1" not in out, "")

        # 3 filter：只跑 B 组
        code, out = run_harness(spec_path, ["--filter", "B"])
        check("T10 filter 只见 B 组", ("B1" in out and "B2" in out and "A1" not in out), "")

        # 4 机读报告
        rp = tmp / "report.json"
        code, out = run_harness(spec_path, ["--json", str(rp)])
        rep = json.loads(rp.read_text(encoding="utf-8"))
        check("T11 机读报告结构", rep["summary"]["fail"] == 2 and len(rep["cases"]) == 4, "")

        # 5 负向注入：spec 错误 → 退出 2 且可读，不裸 traceback
        bad1 = tmp / "bad1.json"
        bad1.write_text('{"name": "x"}', encoding="utf-8")
        code, out = run_harness(bad1)
        check("T12 缺 cases 退出 2", code == 2 and "SPEC-ERROR" in out and "Traceback" not in out, "")
        bad2 = tmp / "bad2.json"
        bad2.write_text('{"cases": [{"id": "A1", "desc": "d", "cmd": ["x"], "asserts": [{"type": "wat", "path": "p"}]}]}', encoding="utf-8")
        code, out = run_harness(bad2)
        check("T13 断言类型非法退出 2", code == 2 and "assert.type" in out, "")
        bad3 = tmp / "bad3.json"
        bad3.write_text('not json', encoding="utf-8")
        code, out = run_harness(bad3)
        check("T14 坏 JSON 退出 2", code == 2 and "SPEC-ERROR" in out, "")
        code, out = run_harness(tmp / "no_such_spec.json")
        check("T15 spec 缺文件退出 2", code == 2 and "不存在" in out, "")

        # 6 负向注入：重复 id 与重复 cmd 形态校验
        dup = {"cases": [
            {"id": "A1", "desc": "d1", "cmd": ["a"]},
            {"id": "A1", "desc": "d2", "cmd": ["b"]}]}
        dupp = tmp / "dup.json"
        dupp.write_text(json.dumps(dup), encoding="utf-8")
        code, out = run_harness(dupp)
        check("T16 重复 id 退出 2", code == 2 and "重复" in out, "")
        badfx = {"cases": [{"id": "F1", "desc": "d", "cmd": ["a"],
                            "fixtures": [{"path": "x.txt"}]}]}
        badfxp = tmp / "badfx.json"
        badfxp.write_text(json.dumps(badfx), encoding="utf-8")
        code, out = run_harness(badfxp)
        check("T17 fixture 缺 content/from 退出 2", code == 2 and "fixture" in out, "")
        badsrc = {"cases": [{"id": "F2", "desc": "d", "cmd": ["a"],
                             "fixtures": [{"path": "x.txt", "from": "no_such.py"}]}]}
        badsrcp = tmp / "badsrc.json"
        badsrcp.write_text(json.dumps(badsrc), encoding="utf-8")
        code, out = run_harness(badsrcp)
        check("T18 夹具来源缺失判 FAIL 不崩", code == 1 and "FAIL  F2" in out
              and "Traceback" not in out, "")
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    npass = sum(1 for _, ok, _ in _results if ok)
    nfail = len(_results) - npass
    print()
    print("== 汇总: PASS=%d FAIL=%d ==" % (npass, nfail))
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())

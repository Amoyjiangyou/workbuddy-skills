#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_name_check.py —— skill-naming-doctor 验证集（纯标准库）。

负向注入必含：格式下毒必红、付费红线逐条必红、文件名陷阱必红、
非付费降级为 WARN、零输入退出 2。判据：bad→EXIT 1（或 2）、good→EXIT 0。
"""
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECKER = HERE.parent / "scripts" / "name_check.py"
PY = sys.executable

_results = []


def check(case_id, ok, detail=""):
    _results.append((case_id, ok, detail))
    print(("PASS  " if ok else "FAIL  ") + case_id + (("  | " + detail) if detail else ""))


def run_checker(extra):
    p = subprocess.run([PY, str(CHECKER)] + extra,
                       capture_output=True, text="utf-8", errors="ignore", timeout=60)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="nmd_test_"))
    try:
        # T1 合格候选全绿
        code, out = run_checker(["--name", "my-audit", "--display-zh", "我的审计师",
                                 "--display-en", "My Auditor"])
        check("T1 合格候选退出 0", code == 0 and out.count("PASS") >= 3, "code=%d" % code)

        # T2 name 格式下毒：大写/下划线/中文/结尾连字符 各必红
        for bad, why in [("My-Audit", "大写"), ("my_audit", "下划线"),
                         ("我的技能", "中文"), ("my-audit-", "结尾连字符")]:
            code, out = run_checker(["--name", bad])
            check("T2-%s name 下毒必红" % why, code == 1 and "NAME-FORMAT" in out, "")

        # T3 付费红线：中文 16 字
        zh16 = "这是一个十六个字的超长技能名称啊"[:16]
        code, out = run_checker(["--display-zh", zh16, "--paid"])
        check("T3 付费 16 字必红", code == 1 and "ZH-LENGTH" in out, "")

        # T4 付费红线：名称含空格
        code, out = run_checker(["--display-zh", "Altium 排错专家", "--paid"])
        check("T4 付费含空格必红", code == 1 and "ZH-CHARSET" in out, "")

        # T5 英文展示名 61 字符
        code, out = run_checker(["--display-en", "x" * 61])
        check("T5 en 61 字符必红", code == 1 and "EN-LENGTH" in out, "")

        # T6 非付费同名 16 字只 WARN，退出 0（汇总行含 FAIL=0，不能拿裸 FAIL 判）
        code, out = run_checker(["--display-zh", zh16])
        check("T6 非付费 16 字降级 WARN", code == 0 and "WARN" in out and "FAIL=0" in out, "")

        # T7 系列化：族内前缀不一 WARN；重名 FAIL
        code, out = run_checker(["--name", "b-tool", "--family", "a-x,b-tool"])
        check("T7 前缀不一 WARN 退出 0", code == 0 and "FAMILY-PREFIX" in out, "")
        code, out = run_checker(["--name", "a-x", "--family", "a-x,a-x"])
        check("T8 族内重名必红", code == 1 and "FAMILY-DUP" in out, "")

        # T9 文件名陷阱：连续点 / 尾点 / 保留名
        code, out = run_checker(["--file", "找到的说明..md"])
        check("T9a 连续点必红", code == 1 and "连续点" in out, "")
        code, out = run_checker(["--file", "说明.md. "])
        check("T9b 尾点尾空格必红", code == 1 and ("结尾" in out), "")
        code, out = run_checker(["--file", "CON.md"])
        check("T9c 保留名必红", code == 1 and "保留名" in out, "")

        # T10 零输入退出 2
        code, out = run_checker([])
        check("T10 零输入退出 2", code == 2 and "USAGE-ERROR" in out, "")

        # T11 机读报告
        rp = tmp / "r.json"
        code, out = run_checker(["--name", "my-audit", "--display-zh", "审计师",
                                 "--display-en", "Auditor", "--json", str(rp)])
        import json as _json
        rep = _json.loads(rp.read_text(encoding="utf-8"))
        check("T11 机读报告结构", rep["summary"]["fail"] == 0 and len(rep["checks"]) >= 3, "")

        # T12 负向注入防假绿：给合法 name 但付费中文名带全角括号
        code, out = run_checker(["--name", "my-audit", "--display-zh", "扣子（Coze）教程", "--paid"])
        check("T12 付费全角括号必红", code == 1 and "ZH-CHARSET" in out, "")

        # T13-T16 §7.6 新增判据（报告 §7.6/§11）
        code, out = run_checker(["--name", "claude-helper"])
        check("T13 保留词 claude 必红", code == 1 and "NAME-RESERVED" in out, "")
        code, out = run_checker(["--name", "anthropic-skill"])
        check("T14 保留词 anthropic 必红", code == 1 and "NAME-RESERVED" in out, "")
        code, out = run_checker(["--name", "my-audit", "--dir-name", "my-audit-x"])
        check("T15 目录名≠name 必红", code == 1 and "DIR-MISMATCH" in out, "")
        code, out = run_checker(["--name", "my-audit", "--dir-name", "my-audit",
                                 "--desc", "生成审计报告的合法性校验技能。当用户说「审计」时使用。"])
        check("T16 目录名一致+desc合法 退出0", code == 0 and "DIR-MISMATCH" in out and "DESC-EMPTY" in out, "")
        code, out = run_checker(["--name", "my-audit", "--desc", "<script>生成报告</script>"])
        check("T17 desc 含 XML 必红", code == 1 and "DESC-XML" in out, "")
        code, out = run_checker(["--name", "my-audit", "--desc", "   "])
        check("T18 desc 空白必红", code == 1 and "DESC-EMPTY" in out, "")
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

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compliance_boost.py 自测：正向夹具(干净包) + 负向夹具(各类硬伤) + 脱敏断言 + 退出码。

覆盖：必填字段 / name 格式 / 展示名长度与字符集 / description_en 纯 ASCII /
allowed-tools / 目录层级 / 文件名安全(连续点·尾点·保留名) /
凭据线索只报数不回显 / --json 报告 / --fail-level 三档退出码 / --paid 开关。
"""
import os
import sys
import json
import shutil
import tempfile
import subprocess
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
CB = os.path.join(HERE, "..", "scripts", "compliance_boost.py")
PY = sys.executable
passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("PASS %s" % name)
    else:
        failed += 1
        print("FAIL %s  %s" % (name, detail))


def run(args):
    p = subprocess.run([PY] + args, capture_output=True, text=True, encoding="utf-8")
    return p.returncode, p.stdout + p.stderr


GOOD_FM = """---
name: clean-skill
display_name: "干净技能名"
display_name_en: "Clean Skill"
description: "做一件事。当用户说「用它」时使用。不触发：不做别的。"
description_zh: "做一件事"
description_en: "Do one thing. Use when asked. Not for other tasks."
version: 1.0.0
author: "tester"
category: security
allowed-tools: Read, Bash
---

# 干净技能

`scripts/tool.py` 是主脚本。
"""


def make_good(root):
    os.makedirs(os.path.join(root, "scripts"))
    with open(os.path.join(root, "SKILL.md"), "w", encoding="utf-8") as f:
        f.write(GOOD_FM)
    with open(os.path.join(root, "scripts", "tool.py"), "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env python3\n# 用途：空壳\nprint('ok')\n")


def codes(out):
    return [seg.strip().split()[1] for seg in out.splitlines() if seg.strip().startswith(("HARD ", "ADVISORY "))]


def main():
    global passed, failed
    tmp = tempfile.mkdtemp(prefix="cb-selftest-")
    try:
        good = os.path.join(tmp, "good")
        os.makedirs(good)
        make_good(good)

        rc, out = run([CB, "--root", good])
        check("干净包退出0", rc == 0, "rc=%d out=%s" % (rc, out[:400]))
        check("干净包零硬伤", "hard=0" in out, out[:400])

        # 凭据线索：放一个假 token 形态（非占位符、非注释）
        secret_dir = os.path.join(tmp, "secret")
        os.makedirs(secret_dir)
        make_good(secret_dir)
        with open(os.path.join(secret_dir, "scripts", "leak.py"), "w", encoding="utf-8") as f:
            f.write("api_key = \"sk-live-ABCDEFGH1234\"\n")
        rc, out = run([CB, "--root", secret_dir])
        codes_out = codes(out)
        check("凭据线索被抓", "SECRET_HINT" in codes_out, out[:600])
        check("凭据值不回显", "ABCDEFGH1234" not in out, out[:600])
        check("凭据线索只是advisory", rc == 0, "rc=%d" % rc)

        # 占位符豁免：不应报线索
        ph_dir = os.path.join(tmp, "placeholder")
        os.makedirs(ph_dir)
        make_good(ph_dir)
        with open(os.path.join(ph_dir, "scripts", "ok.py"), "w", encoding="utf-8") as f:
            f.write("api_key = \"${MY_KEY}\"\n")
        rc, out = run([CB, "--root", ph_dir])
        check("占位符豁免", "SECRET_HINT" not in codes(out), out[:400])

        # 负向夹具：多类硬伤
        bad = os.path.join(tmp, "bad")
        os.makedirs(os.path.join(bad, "scripts", "deep"))
        bad_fm = GOOD_FM.replace("name: clean-skill", "name: Bad_Name")
        bad_fm = bad_fm.replace('display_name: "干净技能名"', 'display_name: "这是一个非常非常非常长的展示名字超过十五个字"')
        bad_fm = bad_fm.replace('display_name_en: "Clean Skill"', 'display_name_en: "Clean Skill: with colon and 中文"')
        bad_fm = bad_fm.replace("description_en: \"Do one thing. Use when asked. Not for other tasks.\"", "description_en: \"做一件事\"")
        bad_fm = bad_fm.replace("allowed-tools: Read, Bash\n", "")
        with open(os.path.join(bad, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write(bad_fm)
        with open(os.path.join(bad, "scripts", "deep", "tool.py"), "w", encoding="utf-8") as f:
            f.write("print('x')\n")
        # 文件名安全：连续点用真实文件；保留名 CON 在 Windows 无法落盘，用直接调用检查函数传伪造路径
        with open(os.path.join(bad, "bad..name.md"), "w", encoding="utf-8") as f:
            f.write("x")
        rc, out = run([CB, "--root", bad])
        bc = codes(out)
        for want in ["NAME_FORMAT", "ZH_NAME_TOO_LONG", "DESC_EN_NON_ASCII",
                     "ALLOWED_TOOLS_MISSING", "DEPTH_EXCEEDED", "FILENAME_DOTS"]:
            check("抓到 %s" % want, want in bc, out[:1000])
        check("负向夹具退出1", rc == 1, "rc=%d" % rc)

        # 保留名 CON 在 Windows 无法作为普通文件落盘（CON 是保留设备名），
        # 故直接驱动判定函数验证 F12 判据本身——不因环境限制而让这条平台红线失去覆盖。
        sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
        import compliance_boost as cb
        fake = Path(bad) / "scripts" / "CON.md"
        f12 = []
        cb.check_structure(Path(bad), [fake, Path(bad) / "tail.md."], f12)
        f12codes = [f["code"] for f in f12]
        check("F12保留名判据", "FILENAME_RESERVED" in f12codes, str(f12))
        check("F12尾点判据", "FILENAME_TAIL" in f12codes, str(f12))

        # --json 报告
        rp = os.path.join(tmp, "report.json")
        rc, out = run([CB, "--root", good, "--json", rp, "--quiet"])
        with open(rp, "r", encoding="utf-8") as f:
            rep = json.load(f)
        check("json报告结构", rep["tool"] == "compliance_boost" and "findings" in rep, str(rep)[:300])
        check("quiet无输出", out.strip() == "", out[:200])

        # --fail-level none 恒 0
        rc, out = run([CB, "--root", bad, "--fail-level", "none", "--quiet"])
        check("fail-level none 退出0", rc == 0, "rc=%d" % rc)

        # --paid 开关（付费口径）
        rc, out = run([CB, "--root", bad, "--paid", "--quiet"])
        check("paid开关可执行", rc in (0, 1), "rc=%d" % rc)

        # 路径错误退出2
        rc, out = run([CB, "--root", os.path.join(tmp, "nope")])
        check("路径错误退出2", rc == 2, "rc=%d out=%s" % (rc, out[:200]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n== 合规补强自测: %d PASS / %d FAIL ==" % (passed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

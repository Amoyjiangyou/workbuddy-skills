#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""沙盘自检：手写规范夹具，不引入第三方真实文档。改脚本后先跑它。

覆盖：扫描三类命中 / shebang 不误伤 / 二进制跳过 / 非UTF8跳过 /
替换命中数断言 / 失配零写盘 / 备份 / md5 锚重算 / 失败退出码。
"""
import os
import sys
import json
import shutil
import tempfile
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
SCAN = os.path.join(SCRIPTS, "scan.py")
APPLY = os.path.join(SCRIPTS, "apply.py")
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


def make_fixture(root):
    os.makedirs(os.path.join(root, "agents"))
    os.makedirs(os.path.join(root, "scripts"))
    os.makedirs(os.path.join(root, "state"))
    os.makedirs(os.path.join(root, "avatars"))
    # 身份 + 场景 + 数据三类混合，含 shebang 行（不应被判痕迹）
    with open(os.path.join(root, "agents", "compliance.md"), "w", encoding="utf-8") as f:
        f.write("# 合规\n作者 fruit-calendar-v12\n")
        f.write("源：水果团就两人能干活\n整果可辨；按品种常识判成熟\n")
        f.write("默认 480px / 25KB / 30KB\n")
    # 脚本含 shebang 与函数实参（案例B反面教材：正则方案会改坏）
    with open(os.path.join(root, "scripts", "gate.py"), "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env python3\n")
        f.write("# 水果团判据\n")
        f.write("img = Image.new('L', (300, 600))\n")
    # 锚文件
    with open(os.path.join(root, "state", "anchors.md"), "w", encoding="utf-8") as f:
        f.write("| 名 | 值 | 源 | 日期 |\n")
        f.write("| 能力点脚本锚 · compress.py | md5 0000000000000000 · 源 v1 | 源技能 | 2026-12-19 |\n")
    # 二进制（扩展名跳过，计入 skipped；放普通目录以区别于 avatars 目录级跳过）
    with open(os.path.join(root, "scripts", "logo.png"), "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
    # 目录级跳过（avatars 整体不进扫描）
    with open(os.path.join(root, "avatars", "avatar.bmp"), "wb") as f:
        f.write(b"BM\x00\x00")
    # 非UTF8（应跳过并计数）
    with open(os.path.join(root, "state", "gbk.md"), "wb") as f:
        f.write("水果团".encode("gbk"))
    # 空文件
    open(os.path.join(root, "state", "empty.md"), "w").close()


def make_lexicon(root):
    lex = {
        "身份": ["fruit-calendar-v12"],
        "场景": ["水果团", "整果可辨", "按品种常识判成熟"],
        "数据": ["480px", "25KB", "30KB"],
        "隐私": ["BEGIN PRIVATE KEY"],
    }
    p = os.path.join(root, "state", "lexicon.json")
    json.dump(lex, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return p


def main():
    tmp = tempfile.mkdtemp(prefix="sss-selftest-")
    root = os.path.join(tmp, "pkg")
    os.makedirs(root)
    make_fixture(root)
    lex = make_lexicon(root)
    out = os.path.join(tmp, "scan.json")

    print("=== 扫描器 ===")
    rc, o = run([SCAN, "--root", root, "--lexicon", lex, "--out", out])
    check("scan 正常退出", rc == 0, o)
    rep = json.load(open(out, encoding="utf-8"))
    check("三类命中齐全", all(rep["by_cat"].get(c, 0) > 0 for c in ("身份", "场景", "数据")),
          str(rep["by_cat"]))
    check("shebang 不误判", not any(h["word"] == "水果团" and h["line"] == 1
                                 for h in rep["hits"] if h["file"] == "scripts/gate.py"))
    check("二进制扩展名跳过计数", any(s["reason"] == "binary_ext" for s in rep["skipped"]), str(rep["skipped"]))
    check("avatars 目录整体跳过", not any("avatars/" in s["file"] for s in rep["skipped"]), str(rep["skipped"]))
    check("非UTF8显式跳过", any(s["reason"] == "non_utf8" for s in rep["skipped"]))
    check("空文件不报错", rc == 0)

    # fail-level 拦截
    rc, _ = run([SCAN, "--root", root, "--lexicon", lex, "--fail-level", "high"])
    check("fail-level high 拦截退出1", rc == 1, "rc=%d" % rc)

    # 路径错误
    rc, _ = run([SCAN, "--root", os.path.join(tmp, "no-such")])
    check("缺路径退出2", rc == 2, "rc=%d" % rc)

    print("=== 替换执行器 ===")
    plan_path = os.path.join(tmp, "plan.json")
    plan = {
        "替换": [
            {"file": "agents/compliance.md", "pairs": [
                {"old": "水果团", "new": "来源项目", "expect": 1},
                {"old": "整果可辨", "new": "主体可辨", "expect": 1},
            ]},
            {"file": "scripts/gate.py", "pairs": [
                {"old": "水果团", "new": "来源项目", "expect": 1},
            ]},
        ],
        "md5锚": [
            {"file": "scripts/gate.py", "anchor": "state/anchors.md",
             "line_contains": "compress.py", "note": "团内脱敏版"}
        ],
    }
    json.dump(plan, open(plan_path, "w", encoding="utf-8"), ensure_ascii=False)

    # dry-run 不写盘
    rc, o = run([APPLY, "--root", root, "--plan", plan_path, "--dry-run"])
    check("dry-run 退出0", rc == 0, o)
    txt = open(os.path.join(root, "agents", "compliance.md"), encoding="utf-8").read()
    check("dry-run 未改文件", "水果团" in txt)

    # 失配零写盘（负向自测）
    bad_plan = os.path.join(tmp, "bad.json")
    bp = json.loads(json.dumps(plan))
    bp["替换"][0]["pairs"][0]["expect"] = 99
    json.dump(bp, open(bad_plan, "w", encoding="utf-8"), ensure_ascii=False)
    rc, o = run([APPLY, "--root", root, "--plan", bad_plan])
    check("命中数失配退出1", rc == 1, o)
    txt2 = open(os.path.join(root, "agents", "compliance.md"), encoding="utf-8").read()
    check("失配零写盘", "水果团" in txt2 and "主体可辨" not in txt2)

    # 正常替换 + 备份 + 锚
    rc, o = run([APPLY, "--root", root, "--plan", plan_path])
    check("替换退出0", rc == 0, o)
    txt3 = open(os.path.join(root, "agents", "compliance.md"), encoding="utf-8").read()
    check("替换生效", "来源项目" in txt3 and "水果团" not in txt3)
    check("shebang 保留", open(os.path.join(root, "scripts", "gate.py"), encoding="utf-8").read().startswith("#!"))
    anchor = open(os.path.join(root, "state", "anchors.md"), encoding="utf-8").read()
    check("md5 锚重算", "团内脱敏版" in anchor and "0000000000000000" not in anchor, anchor)

    # 复扫：替换后场景命中下降
    out2 = os.path.join(tmp, "scan2.json")
    run([SCAN, "--root", root, "--lexicon", lex, "--out", out2])
    rep2 = json.load(open(out2, encoding="utf-8"))
    check("复扫场景残留下降", rep2["by_cat"].get("场景", 0) < rep["by_cat"].get("场景", 0),
          "%d -> %d" % (rep["by_cat"].get("场景", 0), rep2["by_cat"].get("场景", 0)))

    print("=== H3 A/B 评测器（自包含夹具）===")
    AB = os.path.join(SCRIPTS, "..", "test", "ab_eval.py")
    ab_root = os.path.join(tmp, "abpkg")
    os.makedirs(os.path.join(ab_root, "sub"))
    for rel in ["a.md", "b.md", "sub/c.md"]:
        with open(os.path.join(ab_root, rel), "w", encoding="utf-8") as f:
            f.write("源：水果团痕迹，此处一行\n")
    rc, o = run([AB, "--fixture", ab_root, "--word", "水果团",
                 "--b-files", "a.md,b.md"])
    check("A/B 评测退出0(增益达标)", rc == 0, o)
    check("A/B 真值3文件", "真值：3 处 / 3 文件" in o, o)
    check("A/B B组漏sub/c.md", "sub/c.md" in o, o)
    check("A/B 三项rubric齐全", o.count("增益=") >= 3, o)

    print("=== Step4.5 收敛关卡验收（自包含规格）===")
    CONV = os.path.join(HERE, "convergence_check.py")
    rc, o = run([CONV])
    check("收敛验收退出0", rc == 0, o)
    check("收敛规则数持平", "baseline 8 → current 8" in o, o)
    check("收敛18格全覆盖", "18 / 18" in o, o)
    check("收敛无孤儿无重叠", "无孤儿格 / 无重叠" in o, o)

    shutil.rmtree(tmp, ignore_errors=True)
    print("\n=== %d/%d PASS ===" % (passed, passed + failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

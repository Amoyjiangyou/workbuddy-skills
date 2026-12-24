# -*- coding: utf-8 -*-
"""project-market-scout 负向+正向自测集。跑法: python test/selftest.py
退出码: 0 全过 / 1 有挂。"""
import io, json, os, subprocess, sys, tempfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STATS = os.path.join(ROOT, "scripts", "market_stats.py")
BRAND = os.path.join(ROOT, "scripts", "brand_check.py")

RESULTS = []


def run(script, *argv):
    p = subprocess.run([sys.executable, script] + list(argv),
                       capture_output=True, text=True, encoding="utf-8")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def case(name, expect_ok, actual):
    ok = (actual == 0) if expect_ok else (actual != 0)
    RESULTS.append((ok, name, actual))
    print(("OK   " if ok else "FAIL ") + name + "  exit=%d" % actual)


def tmp_comps(names):
    f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump(names, f, ensure_ascii=False)
    f.close()
    return f.name


# ---- market_stats.py ----
c6 = tmp_comps(["闪电代运营", "闪电代运营Pro", "飞驰外卖代运营", "外卖代运营之家",
                "快马代运营", "代运营帮手"])
rc, out = run(STATS, "--track", "外卖代运营", "--competitors-file", c6, "--out",
              os.path.join(tempfile.gettempdir(), "ms1.json"))
case("M1 六家高撞词判饱和 exit0", True, rc)
d = json.load(open(os.path.join(tempfile.gettempdir(), "ms1.json"), encoding="utf-8"))
RESULTS.append((d["tier"] == "饱和", "M1b 档位=饱和", d["tier"]))
print(("OK   " if RESULTS[-1][0] else "FAIL ") + "M1b tier=%s" % d["tier"])

rc, _ = run(STATS, "--track", "外卖代运营", "--competitors-file", c6, "--strict")
case("M2 strict 饱和撞词退出 1", False, rc)

c3 = tmp_comps(["甲代运营", "乙代运营", "丙科技"])
rc, _ = run(STATS, "--track", "外卖代运营", "--competitors-file", c3)
case("M3 三家中度撞词判中度 exit0", True, rc)

c2 = tmp_comps(["甲科技", "乙数据"])
rc, _ = run(STATS, "--track", "冷门赛道", "--competitors-file", c2)
case("M4 两家=样本过薄退出 2", False, rc)

rc, _ = run(STATS, "--track", " ", "--competitors", "甲,乙,丙")
case("M5 空赛道退出 2", False, rc)

rc, _ = run(STATS, "--track", "冷门赛道", "--competitors", "甲,乙,丙,丁,戊,己,庚")
d = json.loads(_) if _.strip().startswith("{") else {}
RESULTS.append((rc == 0 and d.get("tier") == "蓝海", "M6 七家零撞词判蓝海",
                "%s/%s" % (rc, d.get("tier"))))
print(("OK   " if RESULTS[-1][0] else "FAIL ") + "M6 exit=%d tier=%s" % (rc, d.get("tier")))

# ---- brand_check.py ----
comps = "闪电代运营,飞驰外卖代运营,代运营帮手"
rc, _ = run(BRAND, "--name", "闪电代运营", "--competitors", comps)
case("B1 精确撞竞品名退出 1", False, rc)

rc, _ = run(BRAND, "--name", "这是一个超过十五个字符的超长品牌候选名称示例", "--competitors", comps)
case("B2 超长退出 1", False, rc)

rc, _ = run(BRAND, "--name", "闪電代运营", "--competitors", comps)
case("B3 近似名(异体字)相似WARN仍exit0", True, rc)

rc, _ = run(BRAND, "--name", "全网第一代运营", "--competitors", comps)
case("B4 极限词WARN仍exit0", True, rc)

rc, _ = run(BRAND, "--name", "坏:名字", "--competitors", comps)
case("B5 非法字符退出 1", False, rc)

rc, _ = run(BRAND, "--name", "", "--competitors", comps)
case("B6 空名退出 1", False, rc)

rc, out = run(BRAND, "--name", "快马侦察", "--competitors", comps, "--json")
case("B7 正常名+json 输出 exit0", True, rc)
RESULTS.append(("TRADEMARK" in out, "B8 json 含商标免责行", ""))
print(("OK   " if RESULTS[-1][0] else "FAIL ") + "B8 商标免责在 json 中")

# ---- SKILL.md frontmatter 抽查 ----
sk = open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8").read()
for field in ["name: project-market-scout", "version: 1.0.0",
              "author: AI_工具开发者", "category: business-operations",
              "allowed-tools: Read, Write, Edit, Bash, WebSearch",
              "不触发", "官方商标库"]:
    RESULTS.append((field in sk, "S " + field[:24], ""))
    print(("OK   " if RESULTS[-1][0] else "FAIL ") + "SKILL.md 含: " + field)

passed = sum(1 for ok, _, _ in RESULTS if ok)
failed = len(RESULTS) - passed
print("\n== 结论: 过=%d 挂=%d ==" % (passed, failed))
sys.exit(1 if failed else 0)

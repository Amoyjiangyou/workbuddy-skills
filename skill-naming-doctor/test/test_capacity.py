# -*- coding: utf-8 -*-
"""test_capacity.py —— capacity_check.py 自测（零第三方依赖）。

用例组：
  A 正向：已知赛道档位 / 注册表品类 / 策略输出
  B 撞词：饱和赛道撞大词 WARN / --strict 退出 1 / 未撞 PASS / 中度赛道撞词 WARN
  C 负向：语料缺赛道退出 2 / 缺 --track 退出 2 / 品类不存在 MISS 行
"""
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
REFS = Path(__file__).resolve().parent.parent / "references"
CAP = SCRIPTS / "capacity_check.py"
PY = sys.executable

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name,
                        ("  | " + detail[:200]) if (detail and not ok) else ""))


def run(argv):
    p = subprocess.run([PY, str(CAP)] + argv, capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout + p.stderr


def main():
    tmp = Path(tempfile.mkdtemp(prefix="cap_test_"))
    try:
        # ---- A 正向 ----
        code, out = run(["--track", "合同"])
        check("A1 合同赛道饱和档", code == 0 and "TIER   饱和" in out and "100%" in out, out[:300])
        check("A2 有策略与示范名", "ADVICE" in out and "EXEMPLAR" in out, "")
        code, out = run(["--track", "股票"])
        check("A3 股票赛道中度档", code == 0 and "TIER   中度" in out, out[:200])
        code, out = run(["--track", "合同", "--registry-cat", "productivity"])
        check("A4 注册表密度行", code == 0 and "REG    productivity" in out, out[:300])

        # ---- B 撞词 ----
        code, out = run(["--track", "合同", "--name", "合同智能审核助手"])
        check("B1 饱和撞大词 WARN 不拦", code == 0 and "CAP-COLLIDE" in out, out[:250])
        code, out = run(["--track", "合同", "--name", "合同智能审核助手", "--strict"])
        check("B2 --strict 下退出 1", code == 1, out[:250])
        code, out = run(["--track", "合同", "--name", "条款核查法医"])
        check("B3 未撞大词 PASS", code == 0 and "CAP-NAME" in out and "PASS" in out, out[:250])
        code, out = run(["--track", "股票", "--name", "股票行情查询"])
        check("B4 中度赛道撞词 WARN 不拦", code == 0 and "CAP-COLLIDE" in out and "中度" not in out[:0], out[:250])

        # ---- C 负向 ----
        code, out = run(["--track", "不存在的赛道xyz"])
        check("C1 缺赛道退出 2 带 MISS", code == 2 and "CAP-TRACK" in out and "现扫" in out, out[:250])
        code, out = run([])
        check("C2 缺 --track 退出 2", code == 2, out[:150])
        code, out = run(["--track", "合同", "--registry-cat", "no-such-cat"])
        check("C3 品类不存在 MISS 行", code == 0 and "CAP-REG" in out, out[:250])

        # ---- D 治理守卫 ----
        import json as _json
        import time as _time
        cap_corpus = _json.loads((REFS / "capacity-corpus.json").read_text(encoding="utf-8"))
        bad_schema = tmp / "bad_schema.json"
        cap_corpus["_meta"]["schema"] = "some-other/9"
        bad_schema.write_text(_json.dumps(cap_corpus, ensure_ascii=False), encoding="utf-8")
        code, out = run(["--track", "合同", "--corpus", str(bad_schema)])
        check("D1 schema 不符退出 2", code == 2 and "CAP-SCHEMA" in out, out[:250])
        cap_corpus["_meta"]["schema"] = "capacity-corpus/1"
        cap_corpus["_meta"]["built"] = "2020-01-01"
        stale = tmp / "stale.json"
        stale.write_text(_json.dumps(cap_corpus, ensure_ascii=False), encoding="utf-8")
        code, out = run(["--track", "合同", "--corpus", str(stale)])
        check("D2 过期语料 WARN 不硬拦", code == 0 and "CAP-STALE" in out, out[:300])
        good = tmp / "good.json"
        cap_corpus["_meta"]["built"] = _time.strftime("%Y-%m-%d")
        good.write_text(_json.dumps(cap_corpus, ensure_ascii=False), encoding="utf-8")
        code, out = run(["--track", "合同", "--corpus", str(good)])
        check("D3 新鲜语料无 STALE 行", code == 0 and "CAP-STALE" not in out, out[:200])
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    fails = [r for r in RESULTS if not r[1]]
    print("== 汇总: PASS=%d FAIL=%d ==" % (len(RESULTS) - len(fails), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

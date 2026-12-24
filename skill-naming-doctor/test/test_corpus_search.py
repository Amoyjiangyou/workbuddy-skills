# -*- coding: utf-8 -*-
"""test_corpus_search.py —— corpus_search.py 自测（零第三方依赖）。

用例组：
  A 正向：关键词命中两库 / 品类筛选 / 档位筛选 / RAW 外部件检索
  B 边界：--top 截断 / 无 kw 但有 --category 可跑
  C 负向：无命中退出 1 / 缺条件退出 2 / 坏 RAW 件退出 2 且如实报缺
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
SEARCH = SCRIPTS / "corpus_search.py"
REFS = Path(__file__).resolve().parent.parent / "references"
NAMING = REFS / "naming-corpus.json"
CAPACITY = REFS / "capacity-corpus.json"
PY = sys.executable

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name,
                        ("  | " + detail[:200]) if (detail and not ok) else ""))


def run(argv):
    p = subprocess.run([PY, str(SEARCH)] + argv, capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout + p.stderr


def main():
    tmp = Path(tempfile.mkdtemp(prefix="cs_test_"))
    try:
        # 前置：语料文件在位（tag 测试，不是自测本体）
        check("P1 命名样本库在位", NAMING.is_file(), str(NAMING))
        check("P2 容量语料在位", CAPACITY.is_file(), str(CAPACITY))

        # ---- A 正向 ----
        code, out = run(["--kw", "舆情"])
        check("A1 舆情命中 TRACK 行", code == 0 and "TRACK" in out and "饱和" in out, out[:250])
        code, out = run(["--kw", "合同"])
        check("A2 合同命中且含示范名", code == 0 and "合同审查" in out, out[:250])
        code, out = run(["--source", "naming", "--category", "finance", "--top", "20"])
        check("A3 品类筛选只出 finance", code == 0 and "NAMING" in out
              and "finance" in out, out[:250])
        code, out = run(["--kw", "PPT", "--source", "capacity"])
        check("A4 容量库 PPT 赛道", code == 0 and "汇报PPT" in out, out[:250])

        raw = [{"name": "crawl-fast-%d" % i, "description": "爬虫采集工具", "category": "dev",
                "downloads": 100 * i} for i in range(1, 8)]
        raw += [{"name": "paint-pro", "description": "绘画助手", "category": "design", "downloads": 1}]
        raw_p = tmp / "raw.json"
        raw_p.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        code, out = run(["--kw", "爬虫", "--raw", str(raw_p), "--top", "3"])
        check("A5 RAW 件同行检索", code == 0 and "RAW     crawl-fast" in out
              and "== 命中 4 条 ==" in out, out[:300])

        # ---- B 边界 ----
        code, out = run(["--source", "naming", "--top", "2", "--category", "coding"])
        check("B1 top 截断", code == 0 and out.count("NAMING") <= 2, out[:200])
        code, out = run(["--tier", "饱和", "--source", "capacity", "--top", "50"])
        check("B2 档位筛选全饱和", code == 0 and "TRACK" in out
              and "中度" not in out and "蓝海" not in out.split("== 命中")[0].split("TRACK")[0], out[:300])

        # ---- C 负向 ----
        code, out = run(["--kw", "绝不存在的关键词xyz"])
        check("C1 无命中退出 1", code == 1 and "命中 0 条" in out, out[:200])
        code, out = run([])
        check("C2 缺条件退出 2", code == 2, out[:150])
        bad = tmp / "bad_raw.json"
        bad.write_text("{broken", encoding="utf-8")
        code, out = run(["--kw", "x", "--raw", str(bad)])
        check("C3 坏 RAW 件如实报缺退出 2", code == 2 and "RAW-ERR" in out, out[:200])
        code, out = run(["--kw", "x", "--raw", str(tmp / "nope.json")])
        check("C4 RAW 件缺失报缺", code == 2 and "RAW-ERR" in out, out[:200])
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    fails = [r for r in RESULTS if not r[1]]
    print("== 汇总: PASS=%d FAIL=%d ==" % (len(RESULTS) - len(fails), len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""test_distill.py —— market-distill 自测（零第三方依赖）。

用例组：
  A 正向：扫描件+采样件 → 蒸馏 → 结构/档位/预算全对
  G 治理：schema/ttl 字段齐、既有语料体检 PASS、人工改数被拦
  B 负向：缺文件 / 坏 JSON / 结构不符 / 候选不足 → 退出 2
  C 预算：超预算 → 退出 1；放宽 → 退出 0
  D 判定：撞词拆解（复合中文词/PPT 嵌词/大小写）→ 档位正确
  M merged：合并扫描件口径回归——无 query 字段可蒸馏、
    重名赛道 GOV-DUP 兜底、间隔号拆词、薄赛道不误饱和、来源留痕、
    21 赛道量级预算、饱和/中度档位形态复算。
    口径来源：会话工作区 _work/ 下的合并扫描件（文件名含采样日，
    21 条赛道，track+candidates 两键；原件留外部不入包）；
    真实样本永不入包——夹具全部合成，只复刻结构口径与档位形态。
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent / "scripts" / "distill.py"
EXE = sys.executable

VERDICTS = []


def note(case, ok, why=""):
    VERDICTS.append(ok)
    print(("OK   " if ok else "NG   ") + case + (("  | " + why[:180]) if (why and not ok) else ""))


def invoke(extra):
    proc = subprocess.run([EXE, str(ENGINE)] + extra,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding="utf-8", timeout=90)
    return proc.returncode, proc.stdout or ""


def main():
    tmp = Path(tempfile.mkdtemp(prefix="mdg_"))
    try:
        # ---- 夹具 ----
        scan = [
            {"track": "合同审查", "candidates": ["合同审核助手", "合同起草与审核", "合同条款核查",
                                                 "合同风险审查", "合同智能审查"]},
            {"track": "宠物喂养", "candidates": ["宠物成长档案", "喂养睡眠记录"]},
            {"track": "汇报PPT", "candidates": ["述职PPT成稿助手", "汇报提案PPT助手", "PPT写作助手",
                                                 "办公全能助手", "周报一键生成"]},
        ]
        sample = [{"name": "code-review-%d" % i, "category": "productivity", "downloads": 100 + i}
                  for i in range(20)] + \
                 [{"name": "sec-tool-%d" % i, "category": "security", "downloads": 500} for i in range(15)]
        scan_p = tmp / "scan.json"
        scan_p.write_text(json.dumps(scan, ensure_ascii=False), encoding="utf-8")
        sample_p = tmp / "sample.json"
        sample_p.write_text(json.dumps(sample), encoding="utf-8")
        out_p = tmp / "corpus.json"

        # ---- A 正向 ----
        code, out = invoke(["--wb-scan", str(scan_p), "--registry-sample", str(sample_p),
                            "--out", str(out_p), "--note", "自测"])
        c = json.loads(out_p.read_text(encoding="utf-8"))
        note("A1 蒸馏退出 0", code == 0, out)
        note("A2 三赛道入库", len(c["wb_tracks"]) == 3, "")
        note("A3 两品类入库", set(c["registry"]) == {"productivity", "security"}, "")
        note("A4 _meta 含来源与阈值", any("自测" in s for s in c["_meta"]["sources"])
              and c["_meta"].get("sat_min_count") == 4 and c["_meta"].get("sat_min_cov") == 0.6,
              json.dumps(c["_meta"], ensure_ascii=False)[:200])
        ht = next(t for t in c["wb_tracks"] if t["track"] == "合同审查")
        note("A5 饱和档判定", ht["tier"] == "饱和" and ht["top_word_coverage"] >= 0.6,
             json.dumps(ht, ensure_ascii=False))
        note("A6 只留 2 示范名", len(ht["exemplars"]) == 2, "")
        note("A7 密度与热度", c["registry"]["security"]["sample_count"] == 15
              and c["registry"]["security"]["hot_downloads"] == 500, "")
        note("A8 治理字段齐备", bool(c["_meta"].get("schema")) and c["_meta"]["ttl_days"] == 14,
             json.dumps(c["_meta"], ensure_ascii=False)[:150])

        # ---- G 治理校验 ----
        code, out = invoke(["--validate-corpus", str(out_p)])
        note("G1 既有语料治理 PASS", code == 0 and "治理校验 PASS" in out, out[:250])
        c2 = json.loads(out_p.read_text(encoding="utf-8"))
        c2["wb_tracks"][0]["tier"] = "爆满"  # 人工改数
        tamp = tmp / "tampered.json"
        tamp.write_text(json.dumps(c2, ensure_ascii=False), encoding="utf-8")
        code, out = invoke(["--validate-corpus", str(tamp)])
        note("G2 改数被治理校验拦下", code == 3 and ("GOV-CONSIST" in out or "GOV-TIER" in out),
             out[:250])

        # ---- D 判定细节 ----
        ppt = next(t for t in c["wb_tracks"] if t["track"] == "汇报PPT")
        note("D1 PPT 嵌词检出", ppt["top_word"] and "PPT" in (ppt["top_word"] or "").upper(),
             json.dumps(ppt, ensure_ascii=False))
        pt = next(t for t in c["wb_tracks"] if t["track"] == "宠物喂养")
        note("D2 少样本判蓝海/中度", pt["tier"] in ("蓝海", "中度"), "")

        # ---- B 负向 ----
        code, out = invoke(["--wb-scan", str(tmp / "nope.json"), "--out", str(out_p)])
        note("B1 缺扫描件退出 2", code == 2, out)
        bad = tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        code, out = invoke(["--wb-scan", str(bad), "--out", str(out_p)])
        note("B2 坏 JSON 退出 2", code == 2, out)
        empty = tmp / "empty.json"
        empty.write_text("[]", encoding="utf-8")
        code, out = invoke(["--wb-scan", str(empty), "--out", str(out_p)])
        note("B3 空数组退出 2", code == 2, out)
        thin = tmp / "thin.json"
        thin.write_text(json.dumps([{"track": "X", "candidates": ["只有一个"]}], ensure_ascii=False),
                        encoding="utf-8")
        code, out = invoke(["--wb-scan", str(thin), "--out", str(out_p)])
        note("B4 候选不足退出 2", code == 2, out)
        code, out = invoke(["--out", str(out_p)])
        note("B5 缺 --wb-scan 退出 2", code == 2, out)

        # ---- C 预算 ----
        big = [{"track": "赛道%02d" % i,
                "candidates": ["%s超长名字变体一二三四五六七八九十%d" % ("很长的赛道名字" * 3, j)
                               for j in range(8)]}
               for i in range(60)]
        big_p = tmp / "big.json"
        big_p.write_text(json.dumps(big, ensure_ascii=False), encoding="utf-8")
        code, out = invoke(["--wb-scan", str(big_p), "--out", str(tmp / "big_corpus.json"),
                            "--budget-kb", "1"])
        note("C1 超预算退出 1", code == 1, out[:300])
        code, out = invoke(["--wb-scan", str(big_p), "--out", str(tmp / "big_corpus.json"),
                            "--budget-kb", "500"])
        note("C2 放宽预算退出 0", code == 0, out[:200])

        # ---- M merged 口径（wb_scan_merged 扫描件回归）----
        # 合成夹具：复刻「磁盘清理 9 家 6 撞→饱和」「事实核查 9 家 3 撞→中度」
        # 「集成与台账 2 家→中度」与间隔号展示名形态；候选名全新造，不抄真实样本。
        merged = [
            {"track": "污渍巡扫",
             "candidates": ["厨房巡扫记录员", "地板巡扫规划器", "卫浴巡扫清单",
                            "窗户巡扫助手", "家具保养登记", "玻璃巡扫日程",
                            "阳台巡扫提醒", "楼道清洁台账", "车库巡查周报"]},
            {"track": "说辞比照",
             "candidates": ["话术比照登记簿", "承诺比照台账", "口径比照检查单",
                            "售后客服应答簿", "宣传文案打磨器", "合同附页核验单",
                            "工单回复质检仪", "回访记录归档夹", "公告文本校对镜"]},
            {"track": "借物登记", "candidates": ["工具借用登记", "钥匙借还本"]},
            {"track": "分段命名样例",
             "candidates": ["分段命名样例 · 带间隔号的展示名", "另一段式·样例名"]},
        ]
        m_p = tmp / "merged_scan.json"
        m_p.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
        m_out = tmp / "merged_corpus.json"
        code, out = invoke(["--wb-scan", str(m_p), "--registry-sample", str(sample_p),
                            "--out", str(m_out)])
        note("M1 无 query 字段蒸馏退出 0", code == 0, out[:250])
        mc = json.loads(m_out.read_text(encoding="utf-8"))
        zt = next(t for t in mc["wb_tracks"] if t["track"] == "污渍巡扫")
        note("M2 九家六撞判饱和（形态复算）",
             zt["tier"] == "饱和" and zt["candidate_count"] == 9
             and abs(zt["top_word_coverage"] - round(6 / 9, 2)) < 0.02
             and zt["top_word"] == "巡扫",
             json.dumps(zt, ensure_ascii=False))
        bt = next(t for t in mc["wb_tracks"] if t["track"] == "说辞比照")
        note("M3 九家三撞判中度（形态复算）",
             bt["tier"] == "中度" and abs(bt["top_word_coverage"] - round(3 / 9, 2)) < 0.02
             and bt["top_word"] == "比照",
             json.dumps(bt, ensure_ascii=False))
        st = next(t for t in mc["wb_tracks"] if t["track"] == "借物登记")
        note("M4 两家薄赛道判中度不误饱和", st["tier"] == "中度", json.dumps(st, ensure_ascii=False))
        gt = next(t for t in mc["wb_tracks"] if t["track"] == "分段命名样例")
        note("M5 间隔号展示名嵌词可检出", gt["top_word"] == "样例",
             json.dumps(gt, ensure_ascii=False))
        note("M6 来源留痕含扫描件名与赛道数",
             any("merged_scan.json" in s and "4 赛道" in s for s in mc["_meta"]["sources"]),
             json.dumps(mc["_meta"]["sources"], ensure_ascii=False)[:200])
        # 规模口径：21 赛道量级（4 合成 + 17 生成）+ 注册表 → 默认 10KB 预算内退出 0
        scale = merged + [{"track": "规模赛道%02d" % i,
                           "candidates": ["规模赛道%02d之%s%d" % (i, "功能名词", j)
                                          for j in range(4)]}
                          for i in range(17)]
        s_p = tmp / "scale21.json"
        s_p.write_text(json.dumps(scale, ensure_ascii=False, indent=1), encoding="utf-8")
        s_out = tmp / "scale21_corpus.json"
        code, out = invoke(["--wb-scan", str(s_p), "--registry-sample", str(sample_p),
                            "--out", str(s_out)])
        kb = s_out.stat().st_size / 1024.0 if s_out.is_file() else -1
        note("M7 21 赛道量级预算内退出 0", code == 0 and 0 < kb <= 10,
             "exit=%d %.1fKB %s" % (code, kb, out[:150]))
        # 合并漏跑兜底：同名赛道两条直达蒸馏器 → GOV-DUP 拦截退出 3
        dup_p = tmp / "dup_track.json"
        dup_p.write_text(json.dumps(merged[:2] + merged[:2], ensure_ascii=False), encoding="utf-8")
        code, out = invoke(["--wb-scan", str(dup_p), "--out", str(tmp / "dup_corpus.json")])
        note("M8 重名赛道 GOV-DUP 兜底退出 3",
             code == 3 and "GOV-DUP" in out, out[:250])

        # ---- M9/M10 留痕窗纪律（指纹攻防教训固化）----
        # 教训：蒸馏器运行时生成的留痕行「wb-scan: <文件名>（N 赛道，原始件留外部不入包）」
        # 必然与"描述同一文件+赛道数"的文档/测试同窗——描述侧只能变异表达，不许逐字复写。
        # M9 锁留痕行结构契约（正则整体匹配，不硬编码具体文件名+数字连窗）；
        # M10 扫描描述侧源码（本测试 + SKILL.md），确保不存在「文件名.json（N 赛道」逐字连窗。
        m = re.match(r"^wb-scan: .+\.json（(\d+) 赛道，原始件留外部不入包）$",
                     mc["_meta"]["sources"][0])
        note("M9 留痕行结构契约（类型/文件名/赛道数/口径尾注）",
             bool(m) and m.group(1) == "4",
             mc["_meta"]["sources"][0][:150])
        leak = []
        for f in (HERE / "test_distill.py", HERE.parent / "SKILL.md"):
            body = f.read_text(encoding="utf-8")
            if re.search(r"[A-Za-z0-9_]+\.json（\d+ 赛道", body):
                leak.append(f.name)
        note("M10 描述侧源码无留痕窗逐字复写", not leak, "、".join(leak))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    hangs = VERDICTS.count(False)
    print("== 结论: 过=%d 挂=%d ==" % (len(VERDICTS) - hangs, hangs))
    return 1 if hangs else 0


if __name__ == "__main__":
    sys.exit(main())

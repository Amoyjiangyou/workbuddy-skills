#!/usr/bin/env python3
"""selftest：沙盘自检 17 条断言，钉死对账器踩过的判定坑。
跑法: python test/selftest.py，全过打 17/17 PASS。沙盘跑完即删。
"""
import os
import sys
import json
import shutil
import hashlib
import tempfile
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))            # test/
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")     # scripts/
AUDIT = os.path.join(SCRIPTS, "audit_proofs.py")

_results = []


def check(name, fn):
    try:
        ok, why = fn()
    except Exception as exc:  # noqa: BLE001
        ok, why = False, "%s: %s" % (type(exc).__name__, exc)
    _results.append((name, ok, why))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, "  " + why if why else ""))


def sha_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run_audit(ledger, assets, proofs, ban=(), detail=False):
    argv = [sys.executable, AUDIT, "--ledger", ledger, "--assets", assets,
            "--proofs", proofs] + (["--ban"] + list(ban) if ban else []) \
           + (["--detail"] if detail else [])
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


from contextlib import contextmanager as _cm  # noqa: E402


@_cm
def sandbox():
    d = tempfile.mkdtemp(prefix="pr-selftest-")
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def make_case(d, *, disk_map, ledger_items, proofs):
    """disk_map: {fname: bytes}; proofs: {name: text}"""
    assets = os.path.join(d, "assets")
    pdir = os.path.join(d, "proofs")
    os.makedirs(assets)
    os.makedirs(pdir)
    for fn, data in disk_map.items():
        with open(os.path.join(assets, fn), "wb") as f:
            f.write(data)
    for name, text in proofs.items():
        with open(os.path.join(pdir, name + ".txt"), "w", encoding="utf-8") as f:
            f.write(text)
    lp = os.path.join(d, "ledger.json")
    with open(lp, "w", encoding="utf-8") as f:
        json.dump({"items": ledger_items}, f, ensure_ascii=False)
    return lp, assets, pdir


A = b"hero-image-original-bytes"
B = b"image-replaced-on-disk"
C = b"completely-unrelated-proof"
shaA, shaB, shaC = sha_hex(A), sha_hex(B), sha_hex(C)


def proof_txt(target, sha16, extra="许可: CC BY 4.0"):
    return f"目标: {target}\nsha16: {sha16}\n{extra}\n来源页: https://example.com/p/1\n"


def t_all_consistent():
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"hero.png": A},
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA}],
            proofs={"hero": proof_txt("hero.png", shaA[:16])})
        code, out = run_audit(lp, a, p)
        return code == 0 and "一致 1" in out, "exit=%d" % code


def t_stale_uppercase_regression():
    """v2.1.0 修复回归：台账 sha256 大写 + 证内小写 → 必须判陈旧，不许误判漂移。"""
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"hero.png": B},                       # 盘上已是新图
            ledger_items=[{"id": "hero", "file": "hero.png",
                           "sha256": shaA.upper()}],         # 台账大写
            proofs={"hero": proof_txt("hero.png", shaA[:16])})  # 证还指旧图（小写）
        code, out = run_audit(lp, a, p)
        return code == 1 and "陈旧 1" in out and "漂移 0" in out, \
            "exit=%d（大写台账不再误判漂移）" % code


def t_drift():
    """凭证指向完全无关的图：台账与证都对不上 → 漂移。"""
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"hero.png": B},
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA}],
            proofs={"hero": proof_txt("hero.png", shaC[:16])})
        code, out = run_audit(lp, a, p)
        return code == 1 and "漂移 1" in out, "exit=%d" % code


def t_missing_proof():
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"hero.png": A},
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA}],
            proofs={})
        code, out = run_audit(lp, a, p)
        return code == 1 and "无凭证 1" in out, "exit=%d" % code


def t_proof_without_fingerprint():
    """v2.1.0 修复回归：凭证存在但没有 sha16 → 缺指纹，不许算'一致'。"""
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"hero.png": A},
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA}],
            proofs={"hero": "目标: hero.png\n来源页: https://example.com\n许可: CC0\n"})
        code, out = run_audit(lp, a, p)
        return (code == 1 and "凭证缺指纹 1" in out
                and "一致 0" in out), "exit=%d（缺指纹不再白拿 PASS）" % code


def t_ban_scan_case_insensitive():
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"hero.png": A},
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA}],
            proofs={"hero": proof_txt("hero.png", shaA[:16],
                                       extra="许可: cc by-nc 2.0")})  # 小写禁项
        code, out = run_audit(lp, a, p, ban=("CC BY-NC",))
        return code == 1 and "禁项残留 1" in out, "exit=%d（小写禁项也抓）" % code


def t_ban_clean():
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"hero.png": A},
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA}],
            proofs={"hero": proof_txt("hero.png", shaA[:16])})
        code, out = run_audit(lp, a, p, ban=("CC BY-NC", "BY-SA"))
        return code == 0 and "禁项残留 0" in out, "exit=%d" % code


def t_detail_rows():
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"hero.png": A},
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA}],
            proofs={"hero": proof_txt("hero.png", shaA[:16])})
        code, out = run_audit(lp, a, p, detail=True)
        return (code == 0 and "逐文件明细" in out
                and "实盘 " + shaA[:16] in out
                and "证内 " + shaA[:16] in out), "exit=%d（明细含三方指纹）" % code


def t_parse_fullwidth_colon():
    """凭证用全角冒号'：'也要能解析（中文凭证常见）。"""
    sys.path.insert(0, SCRIPTS)
    from audit_proofs import parse_proof
    info = parse_proof("目标：hero.png\nsha16：ABCDEF0123456789\n来源页：https://x.com/1")
    return (info.get("sha16") == "abcdef0123456789"
            and info.get("target") == "hero.png"
            and info.get("source") == "https://x.com/1"), \
        "sha16=%s target=%s" % (info.get("sha16"), info.get("target"))


def t_multi_item_mixed():
    """混合三类一次跑：1 一致 + 1 陈旧 + 1（盘上没文件且没凭证）。
    v2.2.0 起实盘缺失优先于无凭证——实物没了是更根本的病，先报。"""
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"ok.png": A, "stale.png": B},
            ledger_items=[
                {"id": "ok", "file": "ok.png", "sha256": shaA},
                {"id": "stale", "file": "stale.png", "sha256": shaA},
                {"id": "ghost", "file": "ghost.png", "sha256": shaC},
            ],
            proofs={"ok": proof_txt("ok.png", shaA[:16]),
                    "stale": proof_txt("stale.png", shaA[:16])})
        code, out = run_audit(lp, a, p)
        return (code == 1 and "一致 1" in out and "陈旧 1" in out
                and "实盘缺失 1" in out), \
            "exit=%d（ghost 件盘上没文件，按优先级落实盘缺失）" % code


# ------------------------------------------------ v2.2.0 新增：假 PASS 洞与路径

def t_disk_missing_single_out():
    """v2.2.0 修复回归：盘上文件被删 → 实盘缺失单列，不许混进'一致'。"""
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={},                                    # 盘上什么都没有
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA}],
            proofs={"hero": proof_txt("hero.png", shaA[:16])})
        code, out = run_audit(lp, a, p)
        return (code == 1 and "实盘缺失 1" in out and "一致 0" in out), \
            "exit=%d（盘上没东西不再全绿）" % code


def t_ledger_without_sha_single_out():
    """v2.2.0 修复回归：台账条目缺 sha256 字段 → 台账缺指纹单列。"""
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"hero.png": A},
            ledger_items=[{"id": "hero", "file": "hero.png"}],   # 没有 sha256
            proofs={"hero": proof_txt("hero.png", shaA[:16])})
        code, out = run_audit(lp, a, p)
        return (code == 1 and "台账缺指纹 1" in out and "一致 0" in out), \
            "exit=%d" % code


def t_ledger_bad_item_no_silent_skip():
    """v2.2.0 修复回归：台账残条（无 file 字段）单列报告，不许静默跳过。"""
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"hero.png": A},
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA},
                          {"id": "broken", "note": "这条没 file 字段"}],
            proofs={"hero": proof_txt("hero.png", shaA[:16])})
        code, out = run_audit(lp, a, p)
        return (code == 1 and "台账残条 1" in out and "broken" in out
                and "一致 1" in out), "exit=%d（残条进报告，好件照判）" % code


def t_ledger_missing_exit2():
    """台账文件不存在：退出码 2 干净报错，不甩 traceback。"""
    with sandbox() as d:
        _lp, a, p = make_case(
            d,
            disk_map={"hero.png": A},
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA}],
            proofs={"hero": proof_txt("hero.png", shaA[:16])})
        code, out = run_audit(os.path.join(d, "没有这个.json"), a, p)
        return (code == 2 and "不存在" in out and "Traceback" not in out), \
            "exit=%d" % code


def t_assets_dir_missing_exit2():
    """实盘目录不存在：退出码 2 干净报错。"""
    with sandbox() as d:
        lp, _a, p = make_case(
            d,
            disk_map={"hero.png": A},
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA}],
            proofs={"hero": proof_txt("hero.png", shaA[:16])})
        code, out = run_audit(lp, os.path.join(d, "没有目录"), p)
        return (code == 2 and "不存在" in out and "Traceback" not in out), \
            "exit=%d" % code


def t_proofs_dir_missing_exit2():
    """凭证目录不存在：退出码 2 干净报错。"""
    with sandbox() as d:
        lp, a, _p = make_case(
            d,
            disk_map={"hero.png": A},
            ledger_items=[{"id": "hero", "file": "hero.png", "sha256": shaA}],
            proofs={"hero": proof_txt("hero.png", shaA[:16])})
        code, out = run_audit(lp, a, os.path.join(d, "没有目录"))
        return (code == 2 and "不存在" in out and "Traceback" not in out), \
            "exit=%d" % code


def t_new_categories_together():
    """八类判定混合：一致/漂移/实盘缺失/台账残条各归其位，互不污染。"""
    with sandbox() as d:
        lp, a, p = make_case(
            d,
            disk_map={"ok.png": A, "drift.png": B},          # lost.png 不在盘上
            ledger_items=[
                {"id": "ok", "file": "ok.png", "sha256": shaA},
                {"id": "drift", "file": "drift.png", "sha256": shaA},
                {"id": "lost", "file": "lost.png", "sha256": shaC},
                {"id": "broken", "note": "没 file"},
            ],
            proofs={"ok": proof_txt("ok.png", shaA[:16]),
                    "drift": proof_txt("drift.png", shaC[:16]),
                    "lost": proof_txt("lost.png", shaC[:16])})
        code, out = run_audit(lp, a, p)
        return (code == 1 and "一致 1" in out and "漂移 1" in out
                and "实盘缺失 1" in out and "台账残条 1" in out), \
            "exit=%d（四类同场各归其位）" % code


# ---------------- 结论单 / 台账草稿 / 版权特征库 ----------------

SHEET = os.path.join(SCRIPTS, "conclusion_sheet.py")
DRAFT = os.path.join(SCRIPTS, "ledger_draft.py")
PROF = os.path.join(SCRIPTS, "license_profile.py")


def run_script(script, *args):
    r = subprocess.run([sys.executable, script] + list(args),
                       capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def _case_mixed(d):
    """ok(全绿) / nc(禁商用) / nop(无凭证) / nosrc(无来源页) 四件同场。"""
    assets, pdir = os.path.join(d, "assets"), os.path.join(d, "proofs")
    os.makedirs(assets)
    os.makedirs(pdir)
    for fn in ("ok.png", "nc.png", "nop.png", "nosrc.png"):
        with open(os.path.join(assets, fn), "wb") as f:
            f.write(A)
    pr = {"ok": "sha16: %s\n许可: Pexels License\n来源页: https://pexels.com/p/1\n" % shaA[:16],
          "nc": "sha16: %s\n许可: CC BY-NC 4.0\n来源页: https://pixabay.com/p/2\n" % shaA[:16],
          "nosrc": "sha16: %s\n许可: CC0 1.0\n" % shaA[:16]}
    for k, v in pr.items():
        with open(os.path.join(pdir, k + ".txt"), "w", encoding="utf-8") as f:
            f.write(v)
    lp = os.path.join(d, "ledger.json")
    with open(lp, "w", encoding="utf-8") as f:
        json.dump({"items": [{"id": k, "file": k + ".png", "sha256": shaA}
                             for k in ("ok", "nc", "nop", "nosrc")]}, f, ensure_ascii=False)
    return lp, assets, pdir


def t_license_line_not_truncated():
    """凭证「许可: CC BY-NC 4.0」整行解析，不许截成 CC。"""
    sys.path.insert(0, SCRIPTS)
    from audit_proofs import parse_proof
    got = parse_proof("许可: CC BY-NC 4.0\n来源页: https://x.com/1\n").get("license")
    return got == "CC BY-NC 4.0", "license=%r" % got


def t_spdx_alias_families():
    """SPDX 官方 ID 归族：版本号与地区变体不影响判定。"""
    sys.path.insert(0, SCRIPTS)
    from license_profile import lookup
    want = {"CC-BY-NC-4.0": "CC BY-NC", "CC-BY-SA-3.0-AT": "CC BY-SA",
            "CC-BY-ND-2.5": "CC BY-ND", "CC0-1.0": "CC0 1.0",
            "OFL-1.1": "SIL OFL", "Apache-2.0": "Apache 2.0"}
    got = {k: (lookup(k) or {}).get("license") for k in want}
    bad = {k: got[k] for k in want if got[k] != want[k]}
    return not bad, str(bad) if bad else "6/6 归族正确"


def t_sheet_nc_blocks_commercial():
    """物证全绿但许可禁商用 → 该件 ❌，缺口写清用途。"""
    with sandbox() as d:
        lp, a, p = _case_mixed(d)
        code, out = run_script(SHEET, "--ledger", lp, "--assets", a, "--proofs", p,
                               "--as-of", "2026-12-14")
        row = [l for l in out.splitlines() if "| nc |" in l]
        return (code == 1 and bool(row) and "❌ 不可用" in row[0]
                and "禁止商用" in row[0]), (row[0][:64] if row else "no row")


def t_sheet_editorial_allows_nc():
    """同一张 CC BY-NC 在编辑用途下放行（用途轴生效）。"""
    with sandbox() as d:
        lp, a, p = _case_mixed(d)
        code, out = run_script(SHEET, "--ledger", lp, "--assets", a, "--proofs", p,
                               "--use", "editorial", "--as-of", "2026-12-14")
        row = [l for l in out.splitlines() if "| nc |" in l]
        return bool(row) and "❌" not in row[0], (row[0][:64] if row else "no row")


def t_sheet_note_not_downgraded():
    """同为可商用、仅义务不同 → NOTE 只提示不降档（仍 ✅）。"""
    with sandbox() as d:
        lp, a, p = make_case(
            d, disk_map={"a.png": A},
            ledger_items=[{"id": "a", "file": "a.png", "sha256": shaA}],
            proofs={"a": "sha16: %s\n许可: CC BY 4.0\n来源页: https://unsplash.com/p/1\n" % shaA[:16]})
        code, out = run_script(SHEET, "--ledger", lp, "--assets", a, "--proofs", p,
                               "--as-of", "2026-12-14")
        return code == 0 and "| a | ✅ 可交付" in out, "exit=%d" % code


def t_sheet_no_source_is_warn():
    """未登记来源页 → ⚠️（授权链断在第一环）。"""
    with sandbox() as d:
        lp, a, p = _case_mixed(d)
        code, out = run_script(SHEET, "--ledger", lp, "--assets", a, "--proofs", p,
                               "--as-of", "2026-12-14")
        row = [l for l in out.splitlines() if "| nosrc |" in l]
        return bool(row) and "⚠️ 需处理" in row[0], (row[0][:64] if row else "no row")


def t_sheet_unknown_license():
    """许可未登记 → ❓，不臆测。"""
    with sandbox() as d:
        lp, a, p = make_case(
            d, disk_map={"a.png": A},
            ledger_items=[{"id": "a", "file": "a.png", "sha256": shaA}],
            proofs={"a": "sha16: %s\n" % shaA[:16]})
        code, out = run_script(SHEET, "--ledger", lp, "--assets", a, "--proofs", p,
                               "--as-of", "2026-12-14")
        row = [l for l in out.splitlines() if "| a |" in l]
        return bool(row) and "❓" in row[0], (row[0][:64] if row else "no row")


def t_sheet_risk_section():
    """客户知情：收费风险 + 判赔量级参考都在单子里。"""
    with sandbox() as d:
        lp, a, p = _case_mixed(d)
        code, out = run_script(SHEET, "--ledger", lp, "--assets", a, "--proofs", p,
                               "--as-of", "2026-12-14")
        return ("收费风险与补救路径" in out and "判赔量级参考" in out
                and "中位数" in out and "北京互联网法院" in out), \
               "含风险节=%s 含出处=%s" % ("收费风险" in out, "北京互联网法院" in out)


def t_draft_three_states():
    """草稿生成三态：指纹一致 / 指纹不符 / 无凭证。"""
    with sandbox() as d:
        assets, pdir = os.path.join(d, "assets"), os.path.join(d, "proofs")
        os.makedirs(assets)
        os.makedirs(pdir)
        for fn, data in (("a.png", A), ("b.png", B), ("c.png", A)):
            with open(os.path.join(assets, fn), "wb") as f:
                f.write(data)
        with open(os.path.join(pdir, "a.txt"), "w", encoding="utf-8") as f:
            f.write("sha16: %s\n" % shaA[:16])
        with open(os.path.join(pdir, "b.txt"), "w", encoding="utf-8") as f:
            f.write("sha16: %s\n" % shaA[:16])      # 盘上已换图 → 不符
        out_json = os.path.join(d, "draft.json")
        code, out = run_script(DRAFT, "--assets", assets, "--proofs", pdir, "--out", out_json)
        draft = json.load(open(out_json, encoding="utf-8"))
        note = {it["file"]: it["note"] for it in draft["items"]}
        return (code == 0 and "一致" in note["a.png"] and "不符" in note["b.png"]
                and "无凭证" in note["c.png"]), "%d 件三态齐" % len(note)


def t_draft_merge_human_first():
    """--merge：人工核过的授权信息优先，sha256 以实盘现算为准。"""
    with sandbox() as d:
        assets, pdir = os.path.join(d, "assets"), os.path.join(d, "proofs")
        os.makedirs(assets)
        os.makedirs(pdir)
        with open(os.path.join(assets, "a.png"), "wb") as f:
            f.write(A)
        with open(os.path.join(pdir, "a.txt"), "w", encoding="utf-8") as f:
            f.write("sha16: %s\n许可: CC0 1.0\n" % shaA[:16])
        human = os.path.join(d, "human.json")
        with open(human, "w", encoding="utf-8") as f:
            json.dump({"items": [{"id": "a", "file": "a.png", "sha256": "HANDCOPY",
                                  "license": "Adobe Stock 标准授权", "expiry": "2027-06-01"}]},
                      f, ensure_ascii=False)
        out_json = os.path.join(d, "m.json")
        code, _ = run_script(DRAFT, "--assets", assets, "--proofs", pdir,
                             "--merge", human, "--out", out_json)
        it = json.load(open(out_json, encoding="utf-8"))["items"][0]
        return (code == 0 and it["license"] == "Adobe Stock 标准授权"
                and it["expiry"] == "2027-06-01"
                and it["sha256"] == shaA[:16]), "license=%s sha=%s" % (
                    it["license"], it["sha256"][:8])


def t_prof_risk_output():
    """--risk 输出收费陷阱与补救路径。"""
    code, out = run_script(PROF, "--license", "Adobe Stock 标准", "--risk")
    return (code == 0 and "收费陷阱" in out and "补救路径" in out
            and "扩展授权" in out), "exit=%d" % code


def main():
    print("== proof-reconcile selftest ==")
    check("干净样例全过 exit=0", t_all_consistent)
    check("台账大写回归：陈旧不再误判漂移", t_stale_uppercase_regression)
    check("凭证指错图 → 漂移", t_drift)
    check("缺凭证 → 无凭证", t_missing_proof)
    check("凭证缺指纹单列，不混进一致", t_proof_without_fingerprint)
    check("禁项扫描大小写不敏感", t_ban_scan_case_insensitive)
    check("无禁项 exit=0", t_ban_clean)
    check("--detail 逐文件三方指纹", t_detail_rows)
    check("全角冒号解析", t_parse_fullwidth_colon)
    check("混合四类一次跑各归其位", t_multi_item_mixed)
    check("实盘文件被删 → 实盘缺失单列", t_disk_missing_single_out)
    check("台账缺 sha256 → 台账缺指纹单列", t_ledger_without_sha_single_out)
    check("台账残条单列，不再静默跳过", t_ledger_bad_item_no_silent_skip)
    check("台账不存在 → 退出 2 干净报错", t_ledger_missing_exit2)
    check("实盘目录不存在 → 退出 2 干净报错", t_assets_dir_missing_exit2)
    check("凭证目录不存在 → 退出 2 干净报错", t_proofs_dir_missing_exit2)
    check("八类判定混合各归其位", t_new_categories_together)
    check("许可行整行解析不截断", t_license_line_not_truncated)
    check("SPDX 官方 ID 归族", t_spdx_alias_families)
    check("许可禁商用 → 物证全绿也 ❌", t_sheet_nc_blocks_commercial)
    check("编辑用途放行 CC BY-NC", t_sheet_editorial_allows_nc)
    check("同为可商用仅义务不同 → 不降档", t_sheet_note_not_downgraded)
    check("未登记来源页 → ⚠️", t_sheet_no_source_is_warn)
    check("许可未登记 → ❓ 不臆测", t_sheet_unknown_license)
    check("结论单含收费风险与判赔量级", t_sheet_risk_section)
    check("台账草稿三态齐全", t_draft_three_states)
    check("--merge 人工值优先、指纹以实盘为准", t_draft_merge_human_first)
    check("--risk 输出收费陷阱与补救", t_prof_risk_output)
    ok = sum(1 for _n, o, _w in _results if o)
    print("== %d/%d PASS ==" % (ok, len(_results)))
    sys.exit(0 if ok == len(_results) else 1)


if __name__ == "__main__":
    main()

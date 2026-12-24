#!/usr/bin/env python3
"""selftest：沙盘自检，不碰真实数据。34 条断言把 verify_compact / compact /
roundtrip / scan_source_debt / baseline / batch_compact 踩过的坑钉死，
末 4 条用 test/fixtures/real-world/ 的真实样本回归（范例狩猎固化）。
跑法: python test/selftest.py，全过打 34/34 PASS。

沙盘目录用 tempfile，跑完即删，不留任何痕迹。
"""
import os
import sys
import json
import shutil
import tempfile
import subprocess
from contextlib import contextmanager

HERE = os.path.dirname(os.path.abspath(__file__))          # test/
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")   # scripts/
sys.path.insert(0, SCRIPTS)
from verify_compact import (strip_prefix, parse_body, canonical,      # noqa: E402
                            strip_ws_outside_strings, number_tokens)
from roundtrip import compact_text  # noqa: E402

_results = []


def check(name, fn):
    try:
        ok, why = fn()
    except Exception as exc:  # noqa: BLE001
        ok, why = False, "%s: %s" % (type(exc).__name__, exc)
    _results.append((name, ok, why))
    print("[%s] %s%s" % ("PASS" if ok else "FAIL", name,
                         "  " + why if why else ""))


@contextmanager
def sandbox():
    d = tempfile.mkdtemp(prefix="lc-selftest-")
    try:
        yield d
    finally:
        shutil.rmtree(d, ignore_errors=True)


def wf(d, name, text):
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return p


def run_verify(a, b, *extra):
    argv = [sys.executable, os.path.join(SCRIPTS, "verify_compact.py"), a, b] + list(extra)
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def run_roundtrip(a, b=None, *extra):
    argv = [sys.executable, os.path.join(SCRIPTS, "roundtrip.py"), a] \
        + ([b] if b else []) + list(extra)
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def run_compact(a, *extra):
    argv = [sys.executable, os.path.join(SCRIPTS, "compact.py"), a] + list(extra)
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def run_debt(*paths, **kw):
    argv = [sys.executable, os.path.join(SCRIPTS, "scan_source_debt.py")] + list(paths)
    for k, v in kw.items():
        if v is not None:
            argv += ["--" + k.replace("_", "-"), v] if k != "json" else ["--json"]
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def run_baseline(*argv_tail):
    argv = [sys.executable, os.path.join(SCRIPTS, "baseline.py")] + list(argv_tail)
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def run_batch(paths, *extra):
    argv = [sys.executable, os.path.join(SCRIPTS, "batch_compact.py")] + list(paths) + list(extra)
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout + r.stderr


def read_f(p):
    with open(p, "r", encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- fixtures
SAMPLE = json.dumps({"名称": "山楂（药用）", "规格": [{"净重": 1.40, "价": 2}],
                     "备注": "a b  c"}, ensure_ascii=False, indent=2)
COMPACT = json.dumps({"名称": "山楂（药用）", "规格": [{"净重": 1.40, "价": 2}],
                      "备注": "a b  c"}, ensure_ascii=False, separators=(",", ":"))
# 手写字面量夹具：json.dumps 会把 1.40 归一成 1.4、1e3 归一成 1000.0，
# 所以字面量夹具必须手写（这个坑 selftest 第一版自己踩过）。
LITERAL_RAW = '{\n  "净重": 1.40,\n  "倍率": 1e3,\n  "备注": "a b  c"\n}'

# ---------------------------------------------------------------- assertions

def t_clean_pass():
    with sandbox() as d:
        a = wf(d, "old.json", SAMPLE)
        b = wf(d, "new.json", COMPACT)
        code, out = run_verify(a, b)
        return code == 0 and out.count("PASS") == 3 and "[0] 预检: OK" in out, \
            "exit=%d PASS×%d" % (code, out.count("PASS"))


def t_tamper_string_fails():
    """等长替换：字节一模一样、内容早变了。deep equal 必须抓得住。"""
    with sandbox() as d:
        a = wf(d, "old.json", SAMPLE)
        bad = COMPACT.replace("山楂（药用）", "山楂（干制）")  # 等长中文替换
        b = wf(d, "new.json", bad)
        assert len(bad) == len(COMPACT), "夹具必须等长"
        code, out = run_verify(a, b)
        return code == 1 and "[1] deep equal            : FAIL" in out, \
            "exit=%d（等长替换被 [1] 抓住）" % code


def t_num_drift_fails():
    """1.40 → 1.4：语义相等、字面量变了。[3] 必须抓得住。"""
    with sandbox() as d:
        old_raw = '{\n  "净重": 1.40,\n  "价": 2\n}'
        new_raw = '{"净重":1.4,"价":2}'
        a = wf(d, "old.json", old_raw)
        b = wf(d, "new.json", new_raw)
        code, out = run_verify(a, b)
        return code == 1 and "FAIL" in out.split("[3]")[1][:60], \
            "exit=%d（数字漂移被 [3] 抓住）" % code


def t_prefix_variants():
    """module.exports / exports.default 两种前缀 + 数组顶层都要能剥。"""
    cases = [
        "module.exports = " + COMPACT,
        "module.exports=" + COMPACT,
        "exports.default = " + COMPACT,
        "module.exports = " + COMPACT + ";",
        "module.exports = [1,2,3];",
    ]
    for i, text in enumerate(cases):
        got = json.loads(strip_prefix(text))
        want = [1, 2, 3] if i == 4 else json.loads(COMPACT)
        if canonical(got) != canonical(want):
            return False, "case %d 剥前缀失败" % i
    head, body, tail = split_prefix3("module.exports = " + COMPACT + ";")
    if head != "module.exports = " or tail != ";" or json.loads(body) != json.loads(COMPACT):
        return False, "split_prefix 三段切分不对: %r/%r/%r" % (head, tail, body[:20])
    return True, "5 种形态全剥对 + 三段切分正确"


def split_prefix3(text):
    from verify_compact import split_prefix
    return split_prefix(text)


def t_string_ws_preserved():
    """字符串内部空白必须原样保留（'a b  c' 不许变 'a b c'）。"""
    with sandbox() as d:
        a = wf(d, "old.json", SAMPLE)
        b = wf(d, "new.json", COMPACT)
        da, _, _ = parse_body(strip_prefix(read_f(a)))
        db, _, _ = parse_body(strip_prefix(read_f(b)))
        raw_a = strip_ws_outside_strings(SAMPLE)
        raw_b = strip_ws_outside_strings(COMPACT)
        return (da["备注"] == "a b  c" and db["备注"] == "a b  c"
                and raw_a == raw_b), "串内空白两端一致"


def t_roundtrip_two_way():
    """正向复现 + 反向幂等：compact(OLD)==NEW 且 compact(NEW)==NEW。"""
    with sandbox() as d:
        a = wf(d, "old.json", SAMPLE)
        b = wf(d, "new.json", COMPACT)
        code, out = run_roundtrip(a, b)
        return code == 0 and out.count("PASS") == 2, "exit=%d PASS×%d" % (
            code, out.count("PASS"))


def t_roundtrip_detects_hidden_edit():
    """NEW 里混进数据之外的东西（手工排过序的键）→ 正向重放必须 FAIL。"""
    with sandbox() as d:
        a = wf(d, "old.json", SAMPLE)
        sneaky = json.dumps({"规格": [{"价": 2, "净重": 1.40}],          # 键序不同
                             "备注": "a b  c", "名称": "山楂（药用）"},
                            ensure_ascii=False, separators=(",", ":"))
        b = wf(d, "new.json", sneaky)
        code, out = run_roundtrip(a, b)
        return code == 1 and "FAIL" in out, "exit=%d（键序漂移被重放抓住）" % code


def t_roundtrip_idempotent():
    """无 NEW 时走幂等自检：紧凑一次 == 紧凑两次。"""
    with sandbox() as d:
        a = wf(d, "old.json", SAMPLE)
        code, out = run_roundtrip(a)
        return code == 0 and "PASS" in out, "exit=%d" % code


def t_compact_is_fixed_point():
    """紧凑化必须是不动点：compact_text(compact_text(x)) == compact_text(x)。"""
    once = compact_text(SAMPLE)
    return compact_text(once) == once, "两次压一字不差"


def t_number_tokens_outside_strings():
    """字符串里的数字不算 token：'编号123' 不进多重集。"""
    raw = '{"note":"编号123 价格 456", "n": 789}'
    c = number_tokens(raw)
    return ("123" not in c and "456" not in c and c["789"] == 1), \
        "串内 123/456 均不进集，789 进集: tokens=%s" % dict(c)


def t_verify_needs_two_args():
    """参数缺失退出码 2，不抛栈。"""
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "verify_compact.py")],
                       capture_output=True, text=True, encoding="utf-8")
    return r.returncode == 2 and "Traceback" not in r.stderr, \
        "exit=%d" % r.returncode


# ------------------------------------------------ v2.2.0 新增：预检/模式/前缀

def t_verify_missing_file():
    """文件不存在：退出码 2 + 干净中文报错，不许甩 traceback。"""
    with sandbox() as d:
        a = wf(d, "old.json", SAMPLE)
        code, out = run_verify(a, os.path.join(d, "没有这个文件.json"))
        return code == 2 and "文件不存在" in out and "Traceback" not in out, \
            "exit=%d" % code


def t_verify_bad_json():
    """JSON 非法：退出码 1 + 行列定位，不出三证不抛栈。"""
    with sandbox() as d:
        a = wf(d, "old.json", '{"a": 1,}')
        b = wf(d, "new.json", COMPACT)
        code, out = run_verify(a, b)
        return code == 1 and "JSON 非法" in out and "Traceback" not in out \
            and "[1] deep equal" not in out, "exit=%d（预检拦住，三证未执行）" % code


def t_bom_tolerated():
    """带 BOM 的 OLD 也能验：自动剥离 + 预检提示。"""
    with sandbox() as d:
        a = wf(d, "old.json", "\ufeff" + SAMPLE)
        b = wf(d, "new.json", COMPACT)
        code, out = run_verify(a, b)
        return code == 0 and "BOM" in out and out.count("PASS") == 3, \
            "exit=%d（BOM 自动剥离，三证全过）" % code


def t_dup_key_warning():
    """重复键：预检告警提示走 lex，parse 会丢键的事提前暴露。"""
    with sandbox() as d:
        a = wf(d, "old.json", '{"a": 1, "a": 2}')
        b = wf(d, "new.json", '{"a":1,"a":2}')
        code, out = run_verify(a, b)
        return code == 0 and "重复键" in out and "lex" in out, \
            "exit=%d（重复键告警在场）" % code


def t_compact_parse_reference():
    """compact.py parse 模式产物必须与手工标准紧凑化一字不差。"""
    with sandbox() as d:
        a = wf(d, "old.json", SAMPLE)
        code, out = run_compact(a, "--mode", "parse")
        return code == 0 and read_f(a) == COMPACT and "parse 模式已落盘" in out, \
            "exit=%d（产物 == 标准参照）" % code


def t_lex_preserves_literals():
    """lex 模式：1.40 / 1e3 一个字节不动，三证全绿——parse 压不了的文件它压。"""
    with sandbox() as d:
        a = wf(d, "old.json", LITERAL_RAW)
        code, out = run_compact(a, "--mode", "lex")
        got = read_f(a)
        return (code == 0 and "1.40" in got and "1e3" in got
                and "备注" in got and '"倍率":1e3' in got), \
            "exit=%d（字面量保真落盘）" % code


def t_auto_falls_back_to_lex():
    """auto 模式：parse 数字漂移三证不绿 → 自动降档 lex 落盘。"""
    with sandbox() as d:
        a = wf(d, "old.json", LITERAL_RAW)
        code, out = run_compact(a, "--mode", "auto")
        got = read_f(a)
        return (code == 0 and "降档 lex" in out and "1.40" in got and "1e3" in got), \
            "exit=%d（auto 自动降档）" % code


def t_prefix_preserved():
    """.js 数据件压完 module.exports 声明与分号必须还在，require 不崩。"""
    with sandbox() as d:
        a = wf(d, "data.js", "module.exports = " + SAMPLE + ";")
        code, out = run_compact(a, "--mode", "parse")
        got = read_f(a)
        return (code == 0 and got.startswith("module.exports = ")
                and got.rstrip().endswith(";")
                and json.loads(strip_prefix(got)) == json.loads(SAMPLE)), \
            "exit=%d（前缀与分号保留）" % code


def t_size_guard():
    """--max-mb 0：容量守卫生效，退出码 2 不崩。"""
    with sandbox() as d:
        a = wf(d, "old.json", SAMPLE)
        code, out = run_compact(a, "--mode", "parse", "--max-mb", "0")
        return code == 2 and "容量上限" in out and "Traceback" not in out, \
            "exit=%d（守卫拦住）" % code


def t_roundtrip_lex_mode():
    """roundtrip --mode lex：lex 产物两向重放全过。"""
    with sandbox() as d:
        a = wf(d, "old.json", LITERAL_RAW)
        code, out = run_compact(a, "--mode", "lex")
        assert code == 0, "lex 压缩先要过"
        code, out = run_roundtrip(a, None, "--mode", "lex")
        return code == 0 and out.count("PASS") == 1, "exit=%d PASS×%d" % (
            code, out.count("PASS"))


# ------------------------------------------------ v2.3.0 新增：源债/台账/批量

def t_debt_py_clean():
    """py 生成器带紧凑 separators：干净，退出 0。"""
    with sandbox() as d:
        g = wf(d, "build_data.py",
               "out = json.dumps(data, ensure_ascii=False, separators=(',', ':'))\n")
        code, out = run_debt(g)
        return code == 0 and "干净" in out, "exit=%d" % code


def t_debt_py_indent():
    """py 生成器 indent 且无紧凑 separators：源债，退出 1。"""
    with sandbox() as d:
        g = wf(d, "build_data.py", "out = json.dumps(data, indent=2)\n")
        code, out = run_debt(g)
        return code == 1 and "源债" in out and "indent" in out, "exit=%d（抓到缩进源债）" % code


def t_debt_js_variants():
    """js 生成器：默认 stringify 干净；null,2 缩进是源债。"""
    with sandbox() as d:
        g1 = wf(d, "build-a.js", "fs.writeFileSync(p, JSON.stringify(data));\n")
        code1, _ = run_debt(g1)
        g2 = wf(d, "build-b.js", "fs.writeFileSync(p, JSON.stringify(data, null, 2));\n")
        code2, out2 = run_debt(g2)
        return code1 == 0 and code2 == 1 and "stringify" in out2, \
            "clean exit=%d / debt exit=%d" % (code1, code2)


def t_debt_unknown_and_ledger():
    """无写出调用的生成器算存疑不算债；--ledger 台账并入且可读回。"""
    with sandbox() as d:
        g = wf(d, "build_x.py", "print('no json here')\n")
        led = os.path.join(d, "debt_ledger.json")
        code, out = run_debt(g, "--ledger", led)
        ok_ledger = os.path.isfile(led)
        recs = json.load(open(led, encoding="utf-8")) if ok_ledger else []
        return code == 0 and "存疑" in out and ok_ledger and len(recs) == 1 \
            and recs[0]["status"] == "unknown", \
            "exit=%d（存疑不算债，台账 %d 条）" % (code, len(recs))


def t_baseline_capture_compare():
    """capture 落台账 → 不动文件 compare 对上；改一个文件 compare 报漂移退出 1。"""
    with sandbox() as d:
        a = wf(d, "old.json", SAMPLE)
        led = os.path.join(d, "baseline.json")
        code, _ = run_baseline("capture", a, "--ledger", led)
        assert code == 0, "capture 先要过"
        code, out = run_baseline("compare", led)
        ok_same = code == 0 and "对上" in out
        with open(a, "w", encoding="utf-8") as f:
            f.write(COMPACT)  # 文件动了
        code2, out2 = run_baseline("compare", led)
        return ok_same and code2 == 1 and "漂移" in out2, \
            "对上 exit=%d / 漂移 exit=%d" % (code, code2)


def t_baseline_missing_file():
    """capture 文件不存在：退出 2 干净报错。"""
    with sandbox() as d:
        led = os.path.join(d, "baseline.json")
        code, out = run_baseline("capture", os.path.join(d, "没有.json"), "--ledger", led)
        return code == 2 and "不存在" in out and "Traceback" not in out, "exit=%d" % code


def t_batch_mixed():
    """批量：2 件可压 + 1 件坏 JSON → 落盘 2 跳过 1，退出 1，坏件原样。"""
    with sandbox() as d:
        sub = os.path.join(d, "data")
        os.mkdir(sub)
        f1 = wf(sub, "a.json", SAMPLE)
        f2 = wf(sub, "b.json", json.dumps({"清单": list(range(50))}, indent=2))
        bad = wf(sub, "c.json", '{"坏": 1,}')
        bad_before = read_f(bad)
        code, out = run_batch([sub])
        return (code == 1 and "落盘 2 / 跳过 1" in out
                and read_f(f1) == COMPACT
                and read_f(bad) == bad_before), "exit=%d（坏件不动，好件照压）" % code


def t_batch_lex_fallback():
    """批量 auto：字面量件自动走 lex，1.40 保真落盘。"""
    with sandbox() as d:
        sub = os.path.join(d, "data")
        os.mkdir(sub)
        a = wf(sub, "literals.json", LITERAL_RAW)
        code, out = run_batch([sub])
        got = read_f(a)
        return code == 0 and "lex 模式" in out and "1.40" in got and "1e3" in got, \
            "exit=%d（批量内自动降档）" % code


def t_batch_ledger_two_stages():
    """批量 --ledger：动前动后各记一代，条数 = 2×件数。"""
    with sandbox() as d:
        sub = os.path.join(d, "data")
        os.mkdir(sub)
        wf(sub, "a.json", SAMPLE)
        led = os.path.join(d, "batch_ledger.json")
        code, _ = run_batch([sub], "--ledger", led)
        recs = json.load(open(led, encoding="utf-8")) if os.path.isfile(led) else []
        stages = {r.get("stage") for r in recs}
        return code == 0 and len(recs) == 2 and stages == {"before-batch", "after-batch"}, \
            "exit=%d 台账 %d 条 stages=%s" % (code, len(recs), stages)


# ------------------------------------- v2.3.1 新增：真实样本回归（范例狩猎固化）

REALDIR = HERE  # 平台包结构只允许两级目录，夹具拍平放 test/ 直下
REAL_INDENTED = os.path.join(REALDIR, "node-emoji-trimmed.json")
REAL_DIST = os.path.join(REALDIR, "npm-dist-trimmed.json")
REAL_ESM = os.path.join(REALDIR, "countries-index.mjs")


def _real_fixture(name):
    """夹具随包走：缺了就是包坏了，FAIL 而不是 SKIP。"""
    p = os.path.join(REALDIR, name)
    assert os.path.isfile(p), "回归夹具缺失（包不完整）: %s" % p
    return p


def t_real_indented_parse_saves():
    """真实缩进件（node-emoji 60 条）：parse 省幅 > 0，省字节数报告必须真实。"""
    with sandbox() as d:
        src = os.path.join(d, "real.json")
        shutil.copy(_real_fixture("node-emoji-trimmed.json"), src)
        before = os.path.getsize(src)
        code, out = run_compact(src, "--mode", "parse")
        after = os.path.getsize(src)
        return (code == 0 and "parse 模式已落盘" in out and after < before
                and json.loads(read_f(src)) == json.loads(read_f(REAL_INDENTED))), \
            "exit=%d %d→%d B（报告省 0 的 bug 被此条钉死）" % (code, before, after)


def t_real_dist_lex_fallback():
    """真实 npm dist 单行件（emoji-datasource 100 条）：auto 因转义漂移降档 lex。"""
    with sandbox() as d:
        src = os.path.join(d, "real.json")
        shutil.copy(_real_fixture("npm-dist-trimmed.json"), src)
        code, out = run_compact(src, "--mode", "auto")
        got = read_f(src)
        return (code == 0 and "降档 lex" in out and "lex 模式已落盘" in out
                and json.loads(got) == json.loads(read_f(REAL_DIST))), \
            "exit=%d（parse 不绿→lex 兜底，语义不变）" % code


def t_real_dist_idempotent():
    """真实已压缩件二次压缩：不动点在真实字节上成立。"""
    with sandbox() as d:
        src = os.path.join(d, "real.json")
        shutil.copy(_real_fixture("npm-dist-trimmed.json"), src)
        code1, _ = run_compact(src, "--mode", "auto")
        first = read_f(src)
        code2, out2 = run_compact(src, "--mode", "auto")
        return code1 == 0 and code2 == 0 and read_f(src) == first, \
            "exit=%d/%d（二次压缩一字不动）" % (code1, code2)


def t_real_esm_reject():
    """真实 ESM 样本：干净拒绝，退出 1、行列定位、无 traceback。"""
    with sandbox() as d:
        src = os.path.join(d, "real.mjs")
        shutil.copy(_real_fixture("countries-index.mjs"), src)
        before = read_f(src)
        code, out = run_compact(src, "--mode", "auto")
        return (code == 1 and "JSON 非法" in out and "Traceback" not in out
                and read_f(src) == before), \
            "exit=%d（ESM 形态边界，原样未动）" % code


def main():
    print("== lossless-compactor selftest ==")
    check("三证过干净样例", t_clean_pass)
    check("等长替换必 FAIL（字节同内容变）", t_tamper_string_fails)
    check("1.40→1.4 必 FAIL（数字漂移）", t_num_drift_fails)
    check("前缀剥离 5 形态 + 三段切分", t_prefix_variants)
    check("字符串内空白原样保留", t_string_ws_preserved)
    check("两向重放全过", t_roundtrip_two_way)
    check("隐藏键序编辑被重放抓住", t_roundtrip_detects_hidden_edit)
    check("幂等自检（无 NEW 单参）", t_roundtrip_idempotent)
    check("紧凑化是不动点", t_compact_is_fixed_point)
    check("字符串内数字不进 token 多重集", t_number_tokens_outside_strings)
    check("参数缺失退出码 2", t_verify_needs_two_args)
    check("文件不存在 → 退出 2 干净报错", t_verify_missing_file)
    check("JSON 非法 → 预检拦截退出 1", t_verify_bad_json)
    check("BOM 自动剥离照常三证", t_bom_tolerated)
    check("重复键预检告警提示 lex", t_dup_key_warning)
    check("compact parse 产物 == 标准参照", t_compact_parse_reference)
    check("lex 模式字面量保真（1.40/1e3 不动）", t_lex_preserves_literals)
    check("auto 模式 parse 不绿自动降档 lex", t_auto_falls_back_to_lex)
    check(".js 前缀与分号保留（require 不崩）", t_prefix_preserved)
    check("容量守卫 --max-mb 生效", t_size_guard)
    check("roundtrip lex 模式幂等", t_roundtrip_lex_mode)
    check("源债扫描 py 紧凑 → 干净", t_debt_py_clean)
    check("源债扫描 py indent → 源债", t_debt_py_indent)
    check("源债扫描 js 两形态（stringify/null,2）", t_debt_js_variants)
    check("存疑不算债 + 台账落盘", t_debt_unknown_and_ledger)
    check("基线 capture/compare 对账", t_baseline_capture_compare)
    check("基线文件不存在退出 2", t_baseline_missing_file)
    check("批量混合件：坏件不动好件照压", t_batch_mixed)
    check("批量 auto 自动降档 lex", t_batch_lex_fallback)
    check("批量台账动前动后两代", t_batch_ledger_two_stages)
    check("真实缩进件 parse 省幅与报告真实", t_real_indented_parse_saves)
    check("真实 npm dist 件 auto 降档 lex", t_real_dist_lex_fallback)
    check("真实已压缩件二次压缩不动点", t_real_dist_idempotent)
    check("真实 ESM 样本干净拒绝", t_real_esm_reject)
    ok = sum(1 for _n, o, _w in _results if o)
    total = len(_results)
    print("== %d/%d PASS ==" % (ok, total))
    sys.exit(0 if ok == total else 1)


if __name__ == "__main__":
    main()

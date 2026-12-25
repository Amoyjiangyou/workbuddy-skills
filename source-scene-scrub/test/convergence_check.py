#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""收敛关卡验收器（skill-dev-standard Step 4.5 纪律的确定性落地）。

背景：规范指定的 convergence-matrix-tool 在本机/市场/外网均不存在（外网同名异义）。
本脚本不重造那个通用工具，只按规范三条纪律 + 规则数趋势，对本技能判据做确定性验收：
  ① 先分类再写规则：每个坏法类有 >=1 条规则，每条规则声明 covers
  ② 规则覆盖完整：无孤儿格（每个维度性质被覆盖）、无规则重叠（同格 <=1 主规则）
  ③ 矩阵按类验证：程序化生成同义写法，证明"新增写法只改词表/清单，不改脚本"
  + 规则数趋势：current <= baseline（防"测一次修一次"打补丁）

用法：
  python convergence_check.py [--spec <convergence_spec.json>] [--skill-root <技能根>]

退出码：0=收敛；1=未收敛；2=用法/规格错误。
"""
import os
import sys
import json
import argparse
import importlib.util
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.normpath(os.path.join(HERE, ".."))
DEFAULT_SPEC = os.path.join(HERE, "convergence_spec.json")


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def check_spec(spec, errors):
    """纪律①②：分类完整、covers 非空、无孤儿格、无重叠、规则数趋势。"""
    bad = spec.get("bad_kinds", [])
    dims = set(spec.get("dimensions", {}).get("性质", []))
    if not bad:
        errors.append("未分类：bad_kinds 为空")
    covered = {}
    rule_ids = set()
    total_rules = 0
    for bk in bad:
        rules = bk.get("rules", [])
        if not rules:
            errors.append("坏法类 %s 无规则" % bk.get("id"))
        for r in rules:
            total_rules += 1
            rid = r.get("id", "")
            if rid in rule_ids:
                errors.append("规则 id 重复：%s" % rid)
            rule_ids.add(rid)
            covers = r.get("covers", [])
            if not covers:
                errors.append("规则 %s 未声明 covers" % rid)
            for c in covers:
                # cover 形如 "B1×文本"；取 × 后的性质
                parts = c.split("×")
                nature = parts[-1].strip()
                if nature not in dims:
                    errors.append("规则 %s covers 的格 %s 不在维度表" % (rid, nature))
                covered.setdefault(nature, []).append(rid)
    # 孤儿格
    orphans = sorted(dims - set(covered.keys()))
    if orphans:
        errors.append("孤儿格（逃逸面）未被覆盖：%s" % ", ".join(orphans))
    # 重叠：同格主规则 >1（本规格约定每格最多一条主规则）
    overlaps = {g: ids for g, ids in covered.items() if len(ids) > 1}
    if overlaps:
        errors.append("规则重叠（同格>1主规则）：%s" % ", ".join("%s=%s" % (g, ids) for g, ids in overlaps.items()))
    # 规则数趋势
    base = spec.get("baseline_rules")
    cur = spec.get("current_rules")
    if not isinstance(base, int) or not isinstance(cur, int):
        errors.append("规则数趋势缺 baseline_rules/current_rules")
    else:
        if cur > base:
            errors.append("规则数上升（打补丁反模式）：%d -> %d" % (base, cur))
        if cur != total_rules:
            errors.append("current_rules=%d 与实际规则数 %d 漂移" % (cur, total_rules))
    return total_rules, covered


def check_drift(spec, skill_root, errors):
    """规格与实现漂移：每条规则 source 文件存在，机制关键字能在源码定位。"""
    kwmap = {
        "R-scan-walk": ["os.walk", "lower()"],
        "R-scan-skip": ["SKIP_EXT", "SKIP_DIR"],
        "R-scan-shebang": ["line_context", "#!"],
        "R-apply-expect": ["def validate", "expect"],
        "R-apply-exact": ["replace(", "def validate"],
        "R-apply-backup": ["def backup", "copytree"],
        "R-apply-anchor": ["def recompute_anchors", "md5"],
        "R-cb-required": ["REQUIRED_FIELDS", "def parse_frontmatter"],
        "R-cb-format": ["KNABAB", "kebab"],
        "R-cb-length": ["> 15", "> 60"],
        "R-cb-dualtrack": ["description_en", "DESC_NO_TRIGGER"],
        "R-cb-structure": ["def check_structure", "FILENAME"],
        "R-cb-exempt": ["PLACEHOLDER_HINTS", "startswith(\"#\")"],
        "R-cb-redact": ["def check_secret_hints", "samples.append"],
        "R-cb-boundary": ["advisory", "gate_check.py --check-secret"],
    }
    for bk in spec.get("bad_kinds", []):
        for r in bk.get("rules", []):
            rid = r.get("id")
            src = r.get("source", "")
            p = os.path.join(skill_root, src.replace("/", os.sep))
            if not os.path.isfile(p):
                errors.append("规则 %s 的 source 文件不存在：%s" % (rid, src))
                continue
            if rid == "R-taxonomy-triage":
                # 文档规则：校验三档关键词
                txt = open(p, encoding="utf-8").read()
                for token in ("真残留", "假阳性", "裁决保留"):
                    if token not in txt:
                        errors.append("文档规则 %s 缺关键词：%s" % (rid, token))
                continue
            txt = open(p, encoding="utf-8").read()
            for token in kwmap.get(rid, []):
                if token not in txt:
                    errors.append("规则 %s 机制漂移：源码找不到 %s" % (rid, token))


def check_by_class_compliance(errors):
    """纪律③（合规补强检查器专属）：程序化生成同义写法，证明新增写法只改数据不改脚本。

    四坏法类各验一格：
      B1 漏检——换三种必填字段缺失写法，规则应逐一抓到（同一机制、不同数据位置）；
      B2 误报——占位符/注释两种豁免写法，规则不应报凭据；
      B3 泄密——塞入唯一哨兵值，报告 JSON 全文不得出现该值；
      B4 越界——凭据 finding 一律 advisory，且 boundary 明示互指 gate_check。
    """
    import tempfile
    import shutil
    cb = load_module(os.path.join(SKILL_ROOT, "scripts", "compliance_boost.py"), "cv_cb")
    base_fm = ["---", "name: clean-skill", 'display_name: "干净技能名"',
               "display_name_en: Clean Skill", "description: 做一件事。当用户说「用它」时使用。不触发：不做别的。",
               "description_zh: 做一件事", "description_en: Do one thing. Use when asked. Not for other tasks.",
               "version: 1.0.0", "author: tester", "category: security",
               "allowed-tools: Read, Bash", "---", "# 干净技能", ""]
    tmp = tempfile.mkdtemp(prefix="conv-cb-")
    try:
        # B1：三个同义写法——分别删不同必填字段，机制不变只换数据
        for drop_key in ["version", "author", "category"]:
            root = os.path.join(tmp, "pkg-" + drop_key)
            os.makedirs(root)
            lines = [ln for ln in base_fm if not ln.startswith(drop_key + ":")]
            with open(os.path.join(root, "SKILL.md"), "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            codes = [x["code"] for x in cb.run(Path(root))]
            if "FM_FIELD_MISSING" not in codes:
                errors.append("按类验证失败(B1)：删 %s 未被抓到" % drop_key)
        # B2：占位符与注释两种豁免写法
        root = os.path.join(tmp, "exempt")
        os.makedirs(root)
        with open(os.path.join(root, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(base_fm))
        with open(os.path.join(root, "ok.py"), "w", encoding="utf-8") as f:
            f.write("api_key = '${API_KEY}'\n# token = plaintext-should-be-ignored\n")
        codes = [x["code"] for x in cb.run(Path(root))]
        if "SECRET_HINT" in codes:
            errors.append("按类验证失败(B2)：占位符/注释被误报为凭据")
        # B3：唯一哨兵值不得出现在报告任何字段
        sentinel = "SENTINEL_NEVER_LEAK_9F3A"
        root = os.path.join(tmp, "leak")
        os.makedirs(root)
        with open(os.path.join(root, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(base_fm))
        with open(os.path.join(root, "leak.py"), "w", encoding="utf-8") as f:
            f.write("api_key = '%s'\n" % sentinel)
        rep_json = json.dumps(cb.run(Path(root)), ensure_ascii=False)
        if sentinel in rep_json:
            errors.append("按类验证失败(B3)：哨兵值回显进报告")
        # B4：凭据 finding 一律 advisory，boundary 明示互指
        root = os.path.join(tmp, "boundary")
        os.makedirs(root)
        with open(os.path.join(root, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(base_fm))
        with open(os.path.join(root, "leak.py"), "w", encoding="utf-8") as f:
            f.write("token = 'sk-live-ABCDEF1234'\n")  # audit-ignore: 测试夹具，生成到临时包供补强程序 B4 检测，非真实凭据
        secret_findings = [x for x in cb.run(Path(root)) if x["code"] == "SECRET_HINT"]
        if not secret_findings or secret_findings[0]["severity"] != "advisory":
            errors.append("按类验证失败(B4)：凭据 finding 非 advisory")
        if "gate_check.py --check-secret" not in cb.report_boundary():
            errors.append("按类验证失败(B4)：boundary 未互指 gate_check")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_by_class(spec, errors):
    """纪律③：按类验证——程序化生成同义写法，证明新增写法只改数据不改脚本。"""
    import tempfile
    import shutil
    if spec.get("asset") == "compliance-boost":
        check_by_class_compliance(errors)
        return
    sys.path.insert(0, os.path.join(SKILL_ROOT, "scripts"))
    scan = load_module(os.path.join(SKILL_ROOT, "scripts", "scan.py"), "cv_scan")
    apply = load_module(os.path.join(SKILL_ROOT, "scripts", "apply.py"), "cv_apply")

    tmp = tempfile.mkdtemp(prefix="conv-")
    try:
        root = os.path.join(tmp, "pkg")
        os.makedirs(os.path.join(root, "agents"))
        # 同义写法：同一格（B1 漏扫×文本）换三个不同的源项目词
        synonyms = ["源项目代号甲", "源项目代号乙", "源项目代号丙"]
        with open(os.path.join(root, "agents", "a.md"), "w", encoding="utf-8") as f:
            f.write("署名：%s；备注：%s\n" % (synonyms[0], synonyms[1]))
        with open(os.path.join(root, "agents", "b.md"), "w", encoding="utf-8") as f:
            f.write("又见 %s\n" % synonyms[2])
        # 只改词表（数据），不改脚本：三个同义词一起登记
        lex = {"身份": synonyms}
        rep = scan.scan(root, lex)
        if rep["total_hits"] != 3:
            errors.append("按类验证失败：同义写法未全部命中（%d/3）" % rep["total_hits"])
        # 大小写英文同格：同一机制换个写法即可，不改脚本
        lex2 = {"数据": ["TOKEN_ABC"]}
        with open(os.path.join(root, "agents", "c.md"), "w", encoding="utf-8") as f:
            f.write("key = token_abc 小写形态\n")
        rep2 = scan.scan(root, lex2)
        if rep2["total_hits"] != 1:
            errors.append("按类验证失败：英文大小写写法未命中（%d/1）" % rep2["total_hits"])
        # 误报格：shebang 同格换写法仍不误报
        with open(os.path.join(root, "agents", "s.py"), "w", encoding="utf-8") as f:
            f.write("#!/usr/bin/env 源项目代号甲\nprint(1)\n")
        rep3 = scan.scan(root, {"身份": ["源项目代号甲"]})
        shebang_hits = [h for h in rep3["hits"] if h["file"].endswith("s.py")]
        if shebang_hits:
            errors.append("按类验证失败：shebang 同格写法被误报")
        # 误改格：expect 断言机制，换数字写法仍精确
        plan = {"替换": [{"file": "agents/a.md", "pairs": [
            {"old": synonyms[0], "new": "来源项目", "expect": 1}]}]}
        errs, resolved = apply.validate(root, plan)
        if errs:
            errors.append("按类验证失败：expect 机制失效 %s" % errs)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description="收敛关卡验收器")
    ap.add_argument("--spec", default=DEFAULT_SPEC)
    ap.add_argument("--skill-root", default=SKILL_ROOT)
    args = ap.parse_args()
    if not os.path.isfile(args.spec):
        print("错误：规格文件不存在：%s" % args.spec, file=sys.stderr)
        return 2
    try:
        spec = json.load(open(args.spec, encoding="utf-8"))
    except Exception as e:
        print("错误：规格读取失败：%s" % e, file=sys.stderr)
        return 2

    errors = []
    n_rules, covered = check_spec(spec, errors)
    check_drift(spec, args.skill_root, errors)
    check_by_class(spec, errors)

    print("=== 收敛关卡验收（skill-dev-standard Step 4.5）===")
    print("坏法类：%d  规则数：%d（baseline %s → current %s）" %
          (len(spec.get("bad_kinds", [])), n_rules,
           spec.get("baseline_rules"), spec.get("current_rules")))
    print("覆盖格：%d / %d" % (len(covered), len(spec.get("dimensions", {}).get("性质", []))))
    if errors:
        print("!!! 未收敛：")
        for e in errors:
            print("  - " + e)
        return 1
    print("PASS：分类完整 / covers 齐全 / 无孤儿格 / 无重叠 / 规则数持平 / 规格实现一致 / 按类验证通过")
    print("说明：未使用 convergence-matrix-tool 本体（生态内不存在），按规范三条纪律自建确定性验收。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

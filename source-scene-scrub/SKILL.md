---
name: source-scene-scrub
display_name: "上架合规脱敏审计官"
display_name_en: "Pre-publish Compliance Sanitization Auditor"
description: "码道出品，上架前给技能/专家包做两件事：一是全包扫描身份、场景、数据三类 B 类源项目痕迹，真假分流后精确串替换并重算 md5 锚；二是合规补强自检——字段/结构/命名硬伤与凭据线索脱敏提示（只报数量与位置、不回显值）。当用户说「包有没有脱敏干净」「查一下源项目残留」「把这个技能改成通用的」「上架前体检一下」「上架合规过一遍」时使用。命中数断言失败即中止。不触发：不做完整合规认证，不做凭据轮换（归 gate_check 源头处理），不做安全注入扫描；完整 98 项工程纪律门禁归码道团 gate_check.py。"
description_zh: "码道出品：上架前扫 B 类源痕迹并带断言替换 + 合规补强自检（字段/命名/结构硬伤、凭据线索不回显）。不出合规认证；完整门禁归 gate_check。"
description_en: "Madao release: pre-publish B-class source-trace scan with assert-then-replace, plus a compliance booster for field/naming/structure defects and redacted secret hints (count and location only, never values). No compliance certification; full gate belongs to gate_check."
version: 2.0.0
author: "码道"
category: security
allowed-tools: Read, Write, Edit, Bash
agent_created: true
---

# 上架合规脱敏审计官

> v2.0.0 起新增「合规补强」能力：上架前置的字段/结构/命名硬伤自检 + 凭据线索脱敏提示。
> 边界：补强 ≠ 合规认证；完整 98 项工程纪律门禁与 A 类凭据判定在码道团 `gate_check.py`，本技能不重复实现。

## 要证明什么

**证明一个从源项目改造来的技能/专家包，已经不带源项目的身份、场景、数据痕迹，且改写没把文件改坏。**

三类痕迹 + 一个通用面：

- **身份**：指认源作者/源项目的标识（署名、代号、仓库名）。
- **场景**：只在源业务成立的判据/术语（源项目专属业务词）。
- **数据**：绑定源场景的默认规格/数字（默认尺寸、字节预算、计数）。
- **A 类凭据/隐私**：token、私钥块、家目录——**本技能不预置**（默认词表只有 B 类三类）；归团内 `gate_check.py --check-secret`。自定义词表仍可加隐私词。

**命中不等于该删。** 扫描器只报命中，真假分流靠 `references/trace-taxonomy.md`：真残留 → 替换；假阳性 → 保留并移词表；裁决保留 → 保留并写理由。

## 判定口径（一句话）

**这个痕迹在通用交付包里是否同样成立？** 成立 → 公共知识，保留；不成立 → 源场景内容，处置。

判据不是"值看起来随机"，而是"它能不能指认出源项目/源作者，或绑定某个源场景的默认规格"。

> 机制改写自 skill-sanitize（FlameTinary, MIT, https://skillmd.com/skills/flametinary/skill-sanitize ）的"本机内容 vs 公共知识"口径；本技能换成"源场景内容 vs 通用交付内容"。

## 为什么不用正则（反面教材）

虾评 Skill「技能脱敏」众测 10+ 评测者真跑，暴露纯正则方案的八宗罪（shebang 被破坏、坐标吃函数实参、中文吞整句、版本号误判、非 UTF-8 静默跳过、报告计数不符、复扫假安心等）——详见 `references/pitfalls.md`。本技能因此用**精确串替换 + 命中数断言**，不用正则批量改写。

## 动手顺序

```
1. 冻结现状：确认包可写；apply.py 自动备份到 <root>.bak-<时间戳>
2. 建词表：cp templates/lexicon.example.json <工作区>/lexicon.json，填源项目专属词
   （词表只放能指认源项目的词，主题词收进去会满屏假阳性）
3. 跑审计：python scripts/scan.py --root <包根> --lexicon <词表.json> --out <报告.json>
4. 分类处置：逐条过真假分流，决定替换/保留；保留项写理由（audit-skip 标记）
5. 建清单：按 templates/replace-plan.example.json 写替换清单，每处填 expect
6. 先干跑：python scripts/apply.py --root <包根> --plan <清单.json> --dry-run
7. 落盘：python scripts/apply.py --root <包根> --plan <清单.json>
   （先全量校验 expect，失配则 0 文件写盘；通过才备份+替换+重算 md5 锚）
8. 复检：重跑 scan.py，确认残留下降；独立复核（执行者 ≠ 复核者）
```

## 资源

| 文件 | 作用 |
|---|---|
| `scripts/scan.py` | 全包扫描器：`--root --lexicon [--out --json --fail-level high\|medium\|low\|none --quiet]`。默认扫 B 类三类（隐私面需自定义词表），二进制/非 UTF-8 显式跳过计数，shebang 不误判 |
| `scripts/apply.py` | 替换执行器：`--root --plan [--dry-run --no-backup --backup --anchor --report]`。全量 expect 断言，失配 0 写盘，自动备份，md5 锚重算 |
| `scripts/compliance_boost.py` | 上架合规补强：`--root [--paid --json --fail-level --quiet]`。字段/结构/命名硬伤 + 凭据线索脱敏提示（只报数不回显），互指 gate_check |
| `templates/lexicon.example.json` | 词表模板（身份/场景/数据三类数组，隐私可选），换项目只改词不改脚本 |
| `templates/replace-plan.example.json` | 替换清单模板（替换[] + md5锚[]），每处带 expect |
| `references/trace-taxonomy.md` | 三类判据 + 真假分流 + 五步流程 + audit-skip 豁免（机制挂源） |
| `references/pitfalls.md` | 反面教材库（虾评众测八宗罪 + 词表坑 + 自指假红），改脚本前必读 |
| `references/report-template.md` | 脱敏排查报告模板（不回显原值、保留项写理由） |
| `test/selftest.py` | 沙盘自检 26 断言（含收敛验收），改脚本后先跑 `python test/selftest.py` |
| `test/test_compliance_boost.py` | 合规补强自测 20 断言：正向/负向夹具、凭据不回显、占位符豁免、F12 判据、三档退出码 |
| `test/compliance_boost_spec.json` | 合规补强收敛规格：4 坏法类 × 8 规则 × 16 格，baseline=current=8 |
| `test/ab_eval.py` | H3 A/B 量化评测：`--fixture <包根> --word <痕迹词> [--b-files 人工清单] [--out]`。B 组=凭经验列文件裸 grep，A 组=全包扫描，真值=全包 grep。三项 rubric（反编造/结构一致性脚本测 + 越界拒绝人工抽样）取最弱项，≥20% 达标 |
| `test/convergence_spec.json` | Step4.5 收敛规格：4 坏法类 × 8 条判据机制 × 18 个性质格，每条声明 covers，baseline=current=8 |
| `test/convergence_check.py` | 收敛验收器：`--spec [--skill-root]`。校验分类/covers/孤儿格/重叠/规则数趋势/规格实现漂移 + 按类验证（同义写法只改数据不改脚本），退出 0=收敛 |

## 错误码

| 退出码 | scan.py | apply.py |
|---|---|---|
| 0 | 未达 fail-level（默认 none 只报告） | 全部替换成功 / dry-run 成功 |
| 1 | 达到 fail-level 的命中等级 | 命中数失配，0 文件写盘 |
| 2 | 路径/词表/用法错误 | 路径/清单/用法错误 |

## 合规补强（v2.0.0 新增）

上架前除脱敏外，再跑一遍发布前置自检：

```bash
python scripts/compliance_boost.py --root <包根> [--paid] [--json <报告.json>] \
       [--fail-level hard|advisory|none] [--quiet]
```

- **查什么**：frontmatter 九项必填字段、`name` kebab-case、中英文展示名长度/字符集、`description_en` 纯 ASCII、触发词句/边界句、`allowed-tools` 放行、目录层级 ≤1 层、文件名安全（连续点/尾点/系统保留名/非法字符）、SKILL.md 资源引用存在性。
- **凭据怎么管**：只报「命中数量 + 文件:行号」，**不回显任何值**（连首尾字符都不显）；占位符与注释行豁免。完整 A 类判定与凭据轮换归码道团 `gate_check.py --check-secret`。
- **退出码**：0 = 未达 fail-level；1 = 达到/超过；2 = 路径/用法错误。`hard` = 平台上架会拦或路由失灵；`advisory` = 需人工确认但不拦。
- **边界纪律**：本技能**不出合规认证、不签放行**；补强只看发布前置面，不重复 gate_check 的工程纪律门禁。

## 与其他技能的分工

- **横向指纹**（抄没抄）：`empirical-refactor-preflight` 的 `fingerprint_scan.py`。
- **纵向脱敏**（带没带源场景痕迹）：本技能。两者正交，都要跑。
- **A 类凭据/隐私脱敏**（清密码/IP/私钥块）：归团内 `gate_check.py --check-secret`（更准+防泄密预览+硬门禁）；凭据轮换需人工到源头处理。本技能只管 B 类源痕迹。
- **安全注入扫描**：不归本技能，用专用安全扫描器。

## 自检与迭代

改任何脚本后依次跑：`python test/selftest.py`（26/26）、`python test/test_compliance_boost.py`（20/20）、两份收敛验收（主规格 + 合规补强规格，均需 PASS）。词表/白名单可加，每次改动递增 `version` 并写变更说明，不破坏已有触发词。

**优于裸模型的量化证据**：用 `test/ab_eval.py` 在真实脱敏现场复跑——真值 16 处/7 文件，裸 grep 凭经验列 5 文件漏 2 处（87.5%），全包扫描 16/16（100%），三项 rubric 最弱项增益 100%（≥20% 达标）。这解释了为什么本技能存在：人工凭记忆枚举必漏，确定性全包扫描不漏。

**收敛关卡（skill-dev-standard Step 4.5）**：本技能含两个确定性检查器，判据分别外置为主规格与补强规格的数据、脚本零硬编码规则，符合"新增写法只改数据不改判据"。`test/convergence_check.py` 按 `asset` 分派两份规格，共用同一验收器（不重复造校验器）：主规格 4 坏法类 / 8 规则 / 18 格；合规补强规格 4 坏法类 / 8 规则 / 16 格；均规则数 8→8 持平、规格实现不漂移、按类验证通过。规范指定的 `convergence-matrix-tool` 生态内不存在（外网同名异义），故按规范纪律自建验收、不假装跑过该工具；负向自测（注入孤儿格/规则数上升/空 covers）3/3 能抓到；补强规格首轮 9→8 漂移被验收器真实抓到并修正。

## 如何调教本技能（出厂四件套 · 模式 A 人工闸口）

本技能的确定性内核固定，用户可调的是**词表、白名单、处置口径**三处，不许改脚本本体逻辑：

1. **绩效回执**：`apply.py --report <落盘.json>` 记录文件数/替换数/备份路径/锚重算结果，存工作区不混业务输出。负面反馈（误替换/漏替换）必须带可复现的文件:行号，外部因素（编码异常/路径错）只记录不修订。
2. **节点收口**：本技能是短链（扫描→分流→替换→复核），两个大节点停人工闸口——① 分类处置后停，等甲方确认真假分流；② 替换落盘前停，等甲方确认 dry-run 结果。禁止一口气跑完不报告。
3. **断点接续**：`scan.py --out <报告.json>` 与 `apply.py --report` 是独立状态文件，中断后读它们续算，不重扫全程。替换清单 `<清单.json>` 即断点锚。
4. **调教 SOP**：反馈 → 记录（带文件:行号）→ 归因（判据可信度：词表假阳性 / 分流口径 / 断言过严）→ 修订需求单 → 甲方签发 → 发布串联（备份快照 → selftest 冒烟 → md5 锚 → 回滚预案）。默认人工闸口（模式 A）；全自动修订为实验开关（模式 B，默认关闭）。

> 三处可调举例：源项目换词 → 改 `lexicon.json`；某词是假阳性 → 从词表移除或标 audit-skip；某类痕迹要严判 → 在 `references/trace-taxonomy.md` 加分档并写理由。改完跑 selftest 再交付。

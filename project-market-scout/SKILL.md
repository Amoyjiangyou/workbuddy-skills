---
name: project-market-scout
display_name: 立项市场侦察官
display_name_en: Project Market Scout
version: 1.0.0
description: "给新项目做立项市场调研，产出调研报告、竞品清单与品牌命名候选：赛道扫描、饱和判定、取名查重由确定性脚本完成，结论逐条挂来源与证据分级（实证/线索级），采不到的数据如实列缺口不编数。触发词：立项、市场调研、竞品分析、赛道挤不挤、这个项目值不值得做、给项目取名、品牌命名、名字撞不撞、可行性。不触发：智能体/技能资产命名（技能命名医生的活）、技能市场找技能、语料蒸馏；不构成商标检索，品牌注册前必须查官方商标库。"
description_zh: "立项市场调研+品牌命名：竞品货架、饱和三档、证据分级台账、取名查重，确定性脚本逐条判级，缺数据不编数。"
description_en: "Project viability research plus brand naming for a new venture: track scan, competitor shelf, saturation tiers by deterministic script, evidence-graded sources with a gap list instead of invented numbers, and name candidates checked against the competitor set. Use when starting a new project, researching a market, or naming a brand. Not for naming AI skills or agents, and not a trademark search - check the official trademark database before registration."
author: AI_工具开发者
category: business-operations
allowed-tools: Read, Write, Edit, Bash, WebSearch
agent_created: true
---

# 立项市场侦察官

## 用途

把"这个项目值不值得做、叫什么名"从拍脑袋变成证据驱动：赛道扫描、竞品货架、饱和判定、机会风险，产出**立项调研报告**与**命名候选清单**，每条结论挂来源与证据分级。调研在前、命名在后——名字由证据推出来，不是灵光一现。

## 触发条件

- 要开新项目/新产品/新门店/新服务，想先摸市场：赛道挤不挤、对手是谁、差异化在哪、值不值得投。
- 给项目/品牌取名，要撞名查重、合规校验、多候选。
- **不触发**：智能体/技能资产命名（那是 skill-naming-doctor 的活，本技能对象域是商业项目）；技能市场找技能（skill-moremo）；技能市场语料蒸馏回灌（skill-naming-doctor 的「语料维护」章节）；已运营产品的深度经营复盘；**商标近似检索**（本技能不查商标库，品牌注册前必须查官方商标库）。

## 证据纪律（开工第一步，强制）

所有采证按三级分级，逐条进台账：**实证**（可点开的原文/官方页面）> **线索级**（转述/榜单/二手信息，须标注）> **常识口径**（无需引用的公认事实）。禁编数字：没有采证的数字一律标 `[待核]` 或写进数据缺口清单。字段定义与台账格式见 `@references/evidence-rules.md`。

## 流程（四步，按序）

### 第 1 步 · 定题与采证

- 把项目一句话写清：做什么、卖给谁、在哪卖（实体/线上/区域）；
- 用 WebSearch 现扫赛道与竞品，目标 ≥5 家，不足如实报缺；每家记：名称、关键能力、来源、日期、证据级别；
- 采不到的维度（价格带、份额、增速）写进数据缺口清单，不猜不编。

### 第 2 步 · 统计判定（数字由脚本产出落盘，人工不得改写）

```bash
python scripts/market_stats.py --track "赛道词" --competitors "竞品1,竞品2,竞品3" --out stats.json
python scripts/market_stats.py --track "赛道词" --competitors-file comp.json --strict
```

- 自动输出：竞品数、核心撞词、撞词率、饱和档位（阈值随产物写进 `_meta`，口径透明可复查）；
- 档位默认口径（可用 `--sat-count/--sat-cov/--mid-count` 调）：竞品 ≥5 家且撞词率 ≥60% 判**饱和**（禁大词直占，用机制词/场景词/角色词拉开）；撞词率 <20% 判**蓝海**（大词没人占，无论家数，大词直占先占位）；其余判**中度**（大词可带前缀+区分维度）；竞品 <3 家样本过薄**不判档**（退出 2，先补采证再判）。商业市场阈值独立设定，判据思想挂源：借鉴 skill-naming-doctor 赛道容量判定方法论（其零撞词判蓝海实测口径），按商业竞品语境独立实现；
- `--strict` 下达到饱和档且撞中核心词时以非零退出，可挂自动化闸门；
- 退出码：0 正常 / 1 strict 撞词 / 2 用法错或竞品不足。

### 第 3 步 · 品牌命名工作台

- 候选按四域生成：**格式域**（中文 2–10 字或对应英文）、**检索域**（含用户会说出的核心词）、**差异域**（机制词/场景词/角色词，不与饱和大词硬碰）、**合规域**（避开广告法极限词与竞品撞名）；
- 每个候选跑确定性校验：

```bash
python scripts/brand_check.py --name "候选名" --competitors "竞品1,竞品2" --json
```

- 判据：长度 ≤15 字符（按字符数计，英文逐字母算 1）；与竞品名精确一致 = FAIL（退出 1）；相似度 ≥0.72 = WARN；广告法极限词（国家级/最高级/顶级/第一/官方 等）= WARN；
- 退出码：0 通过（仅告警也算过）/ 1 判级不通过 / 2 参数或输入有误；
- **命名归甲方拍板**：助手出候选与判级结论，不自拟定案；定案名与报告一起留痕。

### 第 4 步 · 立项决策包

按 `@references/report-skeleton.md` 七段骨架产出：结论先行 → 市场定义 → 竞品货架 → 饱和判定 → 机会与风险 → 数据缺口清单 → 来源台账；命名候选与查重结果作附录。每段结论必须能回溯到台账行。

## 降级路径

- 无联网/搜索不可用：只基于甲方给的名单做统计与命名校验，报告全维度标 `[待核]`，明写"未经现网采证"，不冒充已调研；
- 竞品不足 3 家：如实报"样本过薄"，档位判蓝海但注明置信度低，不得当实证结论交付。

## 红线

- 不编造竞品、价格、份额、增速——没有采证就标 `[待核]` 或进缺口清单；
- 线索级来源不得写成实证；每条结论可回溯到台账行；
- 不承诺项目成功、盈利、过审；饱和判定是决策参考，不是判决书；
- 不查商标库、不构成商标检索：品牌注册前必须查官方商标数据库；
- 原始采证记录留工作区（如 `_work/`），不塞进任何交付包。

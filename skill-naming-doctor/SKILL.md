---
name: skill-naming-doctor
display_name: 技能命名医生
display_name_en: Skill and Expert Naming Doctor
version: 1.4.0
description: "码道出品，命名候选与合规判级清单一次到位：帮你的新技能/专家/专家团起名一次到位——赛道容量三档派生策略、命名红线、检索双轨、系列化命名、市场查重，新增命名六维评分、发音/词干/缩写/大小写近名四档检测、卡片/详情/检索三层简介产出，简介撰写与市场信号蒸馏回灌内置，确定性脚本逐条判 PASS/FAIL/WARN。当用户说「给技能起名字」「名字合不合规」「名字好不好」「查重」「近名检测」「赛道挤不挤」「写简介」「更新语料」「扫市场蒸馏」时使用。不触发商业项目立项调研、包结构体检、内容审核；不构成商标检索。"
description_zh: "码道出品：技能/专家命名校验+容量语料维护：红线+双轨+六维评分+近名四档+三层简介+查重+蒸馏回灌，确定性脚本逐条判级。当用户说「起名」「名字合不合规」「查重」「近名检测」「写简介」时使用；不触发整包体检与内容审核。"
description_en: "Madao release: name skills, experts and teams right the first time - deliver a naming candidate and compliance verdict list via deterministic scripts: capacity tiers, naming red lines, six-dimension scoring, four-tier near-name detection, three-layer descriptions and market distillation. Use when asked to name a skill, check name compliance, run duplicate or near-name checks, write descriptions, refresh corpus, or scan the market. Not for full-package audits, project research or content moderation; not a trademark search."
author: AI_工具开发者
allowed-tools: Read, Write, Edit, Bash
category: coding
agent_created: true
---

# 技能命名医生

起名是资产的第一道合规关：名字错了，包做得再好也会在平台开包解析时被驳回。本技能管"**起名阶段**"的候选校验；打包后的整包体检交给专用体检器（同一批判据在提交闸门里还会再跑一遍，两处判据同源，不冲突、不重复实现）。

## 触发条件

- 新技能/新专家/专家团要起名、上架前名字拿不准、付费资产命名合规确认、系列技能统一命名。
- **命名评分与近名**：多个候选要按六维打分选优、担心与在售技能撞名/近音/近形/缩写冲突（报告 §7.3/§10.1.2）。
- **简介分层**：要同时产出市场卡片一句话、详情页三段正文、检索关键词三层简介（报告 §10.1.4）。
- 容量语料维护：语料过期（TTL）、缺赛道（CAP-TRACK）、新赛道入库、扫市场蒸馏回灌。
- **不触发**：已打包资产的整包结构体检（那是闸门的活）、名字的营销策划与文案、商业项目立项调研。

## 流程（六步 + 两个子步，按序）

### 第 0 步 · 赛道容量判定（先看挤不挤，再定策略）

```bash
python scripts/capacity_check.py --track "合同" --name "合同智能审核助手"
python scripts/capacity_check.py --track "PPT" --registry-cat productivity
```

- 三档判定：**饱和**（赛道 ≥4 家且核心撞词率 ≥60%）→ 禁大词直占，用差异化机制词/场景词/角色词；**中度** → 大词可带前缀 + 一个区分维度；**蓝海** → 大词直占先占位；
- 实测示例：舆情赛道 5 家「舆情」全撞、前两家简介一字不差；磁盘清理赛道 9 家「清理」撞 67%（饱和）；守卫与合规赛道零撞词（蓝海）——数据与示范名都内置在 `@references/capacity-corpus.json`（统计层 7.8KB / 21 赛道 + 18 注册表品类，原始样本永不入包）；
- 语料没有的赛道会如实报缺：用市场搜索现扫 5 家候选，再走本技能下方「语料维护」章节蒸馏回灌（原始样本留外部，包体积不变）；
- **语料刷新循环**：本包 `references/naming-corpus.json` 的 64 样本（句式参照库，含 9 个 GitHub 高分仓库写法特征）同时也是容量信号的输入源——样本更新后经分桶转换器（`corpus_to_tracks.py`，留工作区不入包）并入蒸馏扫描件重蒸馏（见下方「语料维护」章节），一次采集两处受益；
- `--strict` 下饱和赛道撞核心大词退出 1，可挂进自动化闸门；
- **快速检索与筛选**（起名前摸底、简介写作找参照样本都靠它）：

```bash
python scripts/corpus_search.py --kw 合同                    # 两库都搜（样本+赛道）
python scripts/corpus_search.py --tier 饱和 --source capacity # 只看饱和赛道
python scripts/corpus_search.py --source naming --category finance --top 5
python scripts/corpus_search.py --kw 爬虫 --raw "外部采样件.json"  # 查同行，原始件不入包
```

退出码：0 有命中 / 1 无命中 / 2 用法或语料缺失；输出行前缀标来源（NAMING/TRACK/REG/RAW）。

### 第 1 步 · 出候选名（不改判据、不拍脑袋）

按判据域出 2–3 个候选，每个候选写一句"为什么这个名"：

- **格式域**：`name` 英文小写+数字+连字符、字母开头（全库实证 27/27 如此）；
- **长度域**：付费资产中文展示名 ≤15 字（平台按字符数计，英文逐字母算 1，实测超 1 字即被驳）；英文展示名 ≤60 字符；
- **检索域**：候选名里含用户会说出的核心检索词；描述走双轨（术语轨进 `description` 给 AI 唤起，白话轨进展示简介给人看，禁混写）；
- **系列域**：同族资产统一前缀（如 `xxx-audit` / `xxx-harness`），防检索分散。

判据来源与实证口径逐条标注在 `@references/naming-rules.md`，改判据先改那份文件。

### 第 2 步 · 简介撰写（五件套，语料驱动）

简介不是"一句功能描述"——AI 唤起和用户点选都靠它。按 `@references/desc-recipes.md` 的五件套结构写，句式参照 `@references/naming-corpus.json` 语料库（64 样本，含 55 本机/市场 + 9 个 GitHub 高分仓库写法特征，含正反例）：

1. **能力句**：产出什么成品（可交付物）；
2. **机制句**：怎么保证做对（先…后…/确定性校验/断点续跑——语料 58% 在此拉开差距）；
3. **触发词句**：当用户说「…」时使用（≥5 个具体话术）；
4. **边界句**：不触发…/不构成…（语料仅 13% 有，写了即超市场均值）；
5. **双语**：description_en 与 display_name_en 同步写。

写完跑确定性检查：

```bash
python scripts/desc_check.py --text "简介草稿…"
python scripts/desc_check.py --file SKILL.md   # 连双语字段一起查
```

触发词句缺失 = FAIL 必修；边界句/机制词缺失 = WARN 建议补；值含冒号未加双引号 = FAIL（平台 YAML 实证判据）。

**功能说明书**另走 `@references/doc-recipes.md` 的七段骨架（用途/触发/用法/参数/退出码/降级/红线），段落级句式覆盖率见该文件统计表——操作段照语料归纳，路由段按双轨纪律新写。

### 第 3 步 · 市场查重（撞名不上架）

```bash
python scripts/dup_check.py --name my-skill --display-zh "我的技能"
```

对照语料库（本机已装 + 市场候选样本）三档判定：**精确撞名 = FAIL（必须换名）**；同 family 前缀 = WARN（属系列化命名则正常放行）；展示名相似度 ≥0.72 = WARN（换关键词或加角色词拉开）。语料库随包内置在 `references/naming-corpus.json`，更新语料后查重覆盖面随之增长。

### 第 4 步 · 跑确定性校验

```bash
python scripts/name_check.py --name my-skill --display-zh "我的技能" \
    --display-en "My Skill" --paid --family "my-audit,my-harness"
```

退出码：`0` 无 FAIL（WARN 允许）/ `1` 有 FAIL / `2` 用法错。付费资产务必带 `--paid`（长度与字符集按硬红线判，非付费只 WARN）。文件名拿不准就加 `--file "候选名.md"`（连续点、尾点尾空格、非法字符、系统保留名都会被拦）。

**§7.6/§11 新增硬判据**（`name_check.py`，均挂报告来源）：

```bash
python scripts/name_check.py --name my-skill --dir-name my-skill \
    --desc "生成确定性审计报告。当用户说「审计」时使用。" --paid
```

- `--dir-name` 校验目录名与 `name` 完全一致（报告 §7.6：目录 kebab-case 且与 name 一致）；
- `--desc` 校验非空、无 XML 标签；保留词 `anthropic`/`claude` 命中即 FAIL（报告 §7.6）。

### 第 4.5 步 · 命名评分与近名四档（选优，不替代红线）

红线判"能不能用"，评分判"好不好"——多个候选争名时按分数选。

```bash
python scripts/name_score.py --name my-audit --display-zh "我的审计师" \
    --display-en "My Auditor" --desc "生成确定性审计报告…" --family "my-audit,my-harness"
```

六维打分（报告 §7.3）：贴合度 25% / 可发现性 20% / 可读性 15% / 冲突度 20% / 长度 10% / 一致性 10%，
给出综合分、等级（A/B/C/D）与短板维度。**精确撞名时退出 1**，分数仅供参考、必须换名。

`dup_check.py` 在原有精确/前缀/包含/相似度基础上，新增近名四档（报告 §10.1.2）：
发音相近（中文拼音/英文音码）、词干相近（3 字连续子串/英文去后缀）、缩写冲突、大小写混淆，
逐档 WARN + 冲突度评分。四档为 WARN 级线索，不判 FAIL（中文 2 字 bigram 会切出跨词碎片误伤，已收紧为 3 字）。

### 第 4.6 步 · 三层简介产出（报告 §10.1.4）

```bash
python scripts/desc_layers.py --file SKILL.md
python scripts/desc_layers.py --text "能力陈述…" --name my-skill
```

从已有描述抽三组句子重组为三层，不凭空编造；缺信息标 `[待补]`：
- **L1 卡片层**：一句话 ≤40 字，用于市场卡片/列表；
- **L2 详情层**：能力句 + 触发句 + 边界句三段式（报告 §7.4）；
- **L3 检索层**：术语轨 + 白话轨 + 触发短语，供路由命中。

字段取舍与非标准字段（`Output`/`Perguntar`/`Input`/`Triggers`）见 `@references/field-recipes.md`（报告 §7.5）。
`desc_check.py --file` 另报折叠块 `description: >`（§8.6）、超 1024、XML 标签、非标准字段。

### 第 5 步 · 签发与留痕

- 命名归甲方签发：助手出候选与校验结论，**不自拟、不替甲方拍板**。
- 签发后的名字写进包时，与 `version` 一起做三处同步（frontmatter / 元数据 / 说明文档）。
- 改名属破坏性变更：升 major 版本，并在变更说明里提示"已安装侧唤起可能漂移"。

## 语料维护（蒸馏回灌，第 0 步的供血链）

市场样本动辄几千条，直接塞进包是错误做法：包体积暴涨、上架被拒、语料过期没法增量更新。蒸馏器 `scripts/distill.py` 已内化为本技能能力——**原始样本永不入包，只有统计层进包**，体积受 10KB 硬预算约束。

### 维护流程（四步，按序）

1. **定样本**：市场搜索逐赛道取前 5 候选落盘 `scan.json`（`[{track, query, candidates:[...]}]`）；本包 64 样本（含 9 个 GitHub 高分仓库写法特征）经分桶转换器（`corpus_to_tracks.py`，留工作区，未匹配样本 FAIL 拒绝产出）并入扫描件；行业大样本走注册表 API 分层采样；采样参数（页数/种子/日期）写进 `--note` 保证可复现。
2. **蒸馏**（数字由脚本产出，人工不得改写）：

```bash
python scripts/distill.py --wb-scan scan.json \
    --out references/capacity-corpus.json \
    --note "search_and_install_skills 前五候选；日期/来源"
python scripts/distill.py --validate-corpus references/capacity-corpus.json  # 单独体检既有语料
```

   自动完成撞词统计（复合中文词拆解）、饱和三档判定（阈值写进产物 `_meta`）、体积预算校验（超 10KB 拒绝放行退出 1）。
3. **回灌**：产物原地覆盖 `references/capacity-corpus.json`；回灌后跑一次 `capacity_check.py --track 合同` 冒烟确认可读；schema 变了先改本技能判据文件再改脚本，不倒过来。
4. **留痕**：`_meta.sources` 必须含样本市场来源、采样量、日期、口径限制（如"每赛道仅前 5，容量为下界估计"）；原始扫描件留工作区（`_work/`），不复制进包。

### 治理四件套（蒸馏完成即自检，不过不算蒸馏完）

| 项 | 机制 | 失败表现 |
|---|---|---|
| schema 版本 | 产物带语料格式版本（主版本在蒸馏器 `SCHEMA_MAJOR` 维护），按前缀校验 | `CAP-SCHEMA` 退出 2 |
| 新鲜度 TTL | 产物带蒸馏日期与保质期，消费端启动检查 | `CAP-STALE` WARN（如实提示不硬拦） |
| 一致性 | 档位与阈值重算比对、数值范围、重复赛道 | `GOV-*` FAIL，退出 3，不得回灌 |
| 体积预算 | 统计层 ≤10KB，原始样本永不入包 | `DIST-BUDGET` 退出 1 |

### 维护降级

- 市场搜索不可用：改用注册表 API 单源蒸馏，并在 `_meta.limit` 明写"缺本平台赛道实测"；
- 预算被打破：如实报 FAIL 瘦身，不许静默放宽预算。

## 降级路径

- 校验脚本不可用（无 Python）：按 `@references/naming-rules.md` 的清单人工逐条核对，并在结论里明写"未经脚本校验"。
- 平台口径更新（如长度上限调整）：以平台最新提交说明为准；判据文件先更新再改脚本，不倒过来。

## 红线

- 不发明判据：每条判据都要能指回实证来源（平台报错原文 > 全库实证 > 内部约定），拿不出来源的判据标"假设"。
- 不承诺"保过审"：名字合规是必要条件，平台还有类目资质、描述一致性等其它审核维度。
- 不为凑数放宽判据：付费红线判成 WARN、把 16 字说成"15 字左右"，都算失守。

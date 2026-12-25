# WorkBuddy Skills ⚡

Production-grade skills (agent toolkits) for WorkBuddy / Claude-compatible coding agents. Each skill ships a complete `SKILL.md`, deterministic scripts, and reference fixtures.

[English](#english) | [中文](#中文)

<a name="english"></a>

## Install

```bash
# Install the whole collection
npx skills add Amoyjiangyou/workbuddy-skills

# Or install a single skill
npx skills add Amoyjiangyou/workbuddy-skills/skill-naming-doctor
```

Works with Claude Code, Cursor, Codex, OpenCode, Windsurf, Cline, Trae and 60+ other agents (`--agent` flag).

## Skills

| Skill | What it does |
|---|---|
| **skill-naming-doctor** | Naming candidates & compliance triage for new skills/experts: market capacity strategy, naming red lines, near-name detection, one-pass card/detail/search descriptions with deterministic PASS/FAIL/WARN scoring. |
| **project-market-scout** | Pre-project market research: track scanning, competitor lists, brand naming candidates. Deterministic scripts, evidence-graded conclusions (verified / lead-level), honest gap reporting. |
| **lossless-compactor** | Lossless compaction of `.js`/`.json` data artifacts with three-certificate verification (deep equal, byte-identical modulo whitespace, numeric token multiset). |
| **proof-reconcile** | License audit ledger & four-tier verdicts: sha256 machine-fingerprint reconciliation, clause provenance, permission gap analysis before delivery. |
| **regression-harness** | Freeze skill/package/script regression specs into a reusable case library; one command runs all positive/negative cases in sandbox with PASS/FAIL reports and machine-readable JSON. |
| **kb-corpus-pipeline** | Knowledge-base & corpus ingestion pipeline: layered index navigation, PDF/Excel ingestion via learned references, deterministic ruling-based adjudication before entries enter the KB. |
| **skill-moremo** | Skill discovery & evaluation meta-skill: compile natural-language needs into bilingual retrieval terms, recall across public skill registries, dedupe, and rank with health scores & cost models. |
| **source-reliability** | Evidence-grading ledger: four-factor verifiability (traceable, attributed, independently checkable, time-stamped), verbatim quote verification, same-source dedupe, conflict double-column presentation. |
| **source-scene-scrub** | Pre-publish scrubbing for skill/expert packages: identity/scene/data trace classification, precise string replacement with md5 anchor recomputation, compliance self-check boost. |

## Design principles

- **Deterministic over vibes**: every verdict is backed by a script with stable inputs/outputs, not free-form judgment.
- **Honest reporting**: when data cannot be sourced, report the gap instead of fabricating.
- **Verification-first**: positive *and* negative cases ship with the skills that produce artifacts.

<a name="中文"></a>

## 安装

```bash
# 安装全部技能
npx skills add Amoyjiangyou/workbuddy-skills

# 或安装单个技能
npx skills add Amoyjiangyou/workbuddy-skills/skill-naming-doctor
```

支持 Claude Code、Cursor、Codex、OpenCode、Windsurf、Cline、Trae 等 60+ 智能体（用 `--agent` 指定）。

## 技能清单

| 技能 | 用途 |
|---|---|
| **skill-naming-doctor** | 技能/专家命名候选与合规判级：赛道容量派生策略、命名红线、近名四档检测、卡片/详情/检索三层简介，确定性脚本逐条判 PASS/FAIL/WARN |
| **project-market-scout** | 新项目立项市场调研：赛道扫描、竞品清单、品牌命名候选；结论逐条挂来源与证据分级（实证/线索级），采不到的数据如实列缺口不编数 |
| **lossless-compactor** | `.js`/`.json` 数据件无损紧凑化，三证验证（deep equal、剥空白逐字节、数字 token 多重集）齐全才放行 |
| **proof-reconcile** | 授权审计台账与四档结论单：sha256 逐字节核机器指纹、条款出处逐条挂、许可缺口分析 |
| **regression-harness** | 把技能/包/脚本的回归用例固化为 spec 用例库；单命令跑全部正负用例，沙箱夹具自建，出 PASS/FAIL 报告与机读 JSON |
| **kb-corpus-pipeline** | 语料知识库加工入库流水线：分层索引导航、PDF/Excel 按参考方法处理、裁决参数入库前的确定性裁定 |
| **skill-moremo** | 技能检索与评估元技能：自然语言需求编译为中英检索词，三层召回（本地/市场/生态）、去重、按健康分与成本模型排序 |
| **source-reliability** | 证据分级台账：可溯源/出处明确/可独立复核/时效标注四要素，引文逐字校验、同源去重、冲突双列并陈 |
| **source-scene-scrub** | 技能/专家包上架前脱敏审计：身份/场景/数据三类痕迹分类、精确串替换并重算 md5 锚、合规补强自检 |

## License

MIT

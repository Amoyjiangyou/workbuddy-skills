---
name: regression-harness
display_name: 一键回归 Harness
display_name_en: Spec-Driven Regression Harness
version: 1.1.1
description: "码道出品，把技能、包、脚本的回归用例固化 spec 用例库，产出 PASS/FAIL 报告与机读 JSON：单命令跑全部正负用例，沙箱夹具自建自删，破坏性负向默认跳过，支持多资产批量回归。当用户说「改了判据会不会跑坏别的用例」「交付前跑一遍回归」「这几个技能批量回归」时使用。不替代功能测试与单元测试，不做 CI 平台；用例须先固化入库，临场手写用例不属本技能。"
description_zh: "码道出品：spec 用例库+单命令正负向回归，沙箱夹具自建自删，机读报告，判据变更后一键复跑。"
description_en: "Madao release: turn regression cases into a spec library and run all positive/negative cases with one command - sandbox fixtures included, machine-readable report."
author: AI_工具开发者
allowed-tools: Read, Write, Edit, Bash
category: coding
agent_created: true
---

# 一键回归 Harness

把"每次改完手动点一遍"固化成**一份 spec + 一条命令**。核心价值是确定性：用例库是 JSON 契约，执行器是零依赖脚本，报告带机读 JSON，CI 接入只需一行调用。

## 触发条件

- 用户要求给脚本/技能/包建回归测试、跑回归、把散落的测试固化成用例库。
- 资产改动后要验证"没把旧的做坏"（回归）、CI 要接一条命令的验证入口。
- **不触发**：给模型技能做行为压测（那是多轮模型调用的另一类活）、包结构体检（有专用体检器）。

## 流程（四步，按序）

### 第 1 步 · 定判据分组

先分类再写用例：这类资产只有哪几种坏法？按四组组织，一种坏法一条用例：

| 组 | 覆盖 | 形态 |
|---|---|---|
| A 核心正向 | 主路径真能走通 | 正常参数 → 退出 0 + 关键产物断言 |
| B 闸门负向 | 坏输入必须红，不许静默兜底 | 缺参 → 退出 2；坏输入 → 退出 1 + 禁词 Traceback |
| C 破坏性负向 | 检查器必须能抓真问题 | `destructive: true`，默认跳过，有人值守才开 |
| D 包级一致性 | 包本身没散架 | 版本三处一致、字段同步的 contains/json_eq 校验 |

spec 字段与断言类型的完整契约见 `@references/spec-schema.md`，写 spec 前先读它，字段名以 schema 文件为准。

### 第 2 步 · 写 spec

- spec 是唯一真源：改判据**先改 spec**（此刻必 FAIL），再改实现，最后全绿——顺序反了就是"测一次修一次"。
- 断言不得固化未经核验的外部事实；涉及外部数字只校验出处/口径。
- 夹具写在 `fixtures` 里，跑在独立沙箱、跑完自删，不要在工作区手工建夹具文件。

### 第 3 步 · 跑回归

```bash
python scripts/run_regression.py --spec test/demo_spec.json --json regression_report.json
```

包内 `test/demo_spec.json` 是可真跑的最小演示（两条用例，全绿），改自己的资产时照它的结构换成你的用例库。退出码：`0` 全过（SKIP 不算失败）/ `1` 有 FAIL / `2` spec 或用法错误。破坏性用例（C 组）默认 SKIP，确认无人值守风险后再加 `--with-destructive`。调试单条用 `--filter <id前缀>`；`--json` 的报告文件是运行产物，写到工作区，不随包分发。

### 第 4 步 · 收敛与迭代

- FAIL 先读 `detail` 列（哪条断言、期望什么实得什么），修完重跑。
- 资产每次升版前跑全套；回归不过不打包。
- 删旧用例必须在 spec 里写明合并去向，不许静默消失。

### 批量回归（v1.1.0 起，升级包/码道包挂载件一次验完）

当一批技能要一起交付，每个技能各有一份 spec 时，人工逐个跑必漏。用批量编排器：

```bash
python scripts/run_batch.py <spec目录> [--json report.json] [--fail-fast]
```

- **发现规则**：目录下（含一层子目录）所有 `.json` 且顶层含非空 `cases` 数组即视为 spec，其余 json（如机读报告）静默跳过，不误报。
- **零口径漂移**：编排器只做发现与汇总，判定全部复用 `run_regression.py`，不复制第二套判据。
- `--fail-fast`：首个失败 spec 后其余标 `NOT-RUN` 并打印，不静默漏跑。
- 退出码：`0` 全部 spec 全过 / `1` 任一 spec FAIL / `2` 目录错误或没发现 spec。
- 机读汇总报告 `--json`：逐 spec 状态 + 总 PASS/FAIL/SKIP + 失败 spec 数。

沙盘自检：`python test/test_batch.py` 10 条断言全过打 `10/10 PASS`——覆盖发现规则、干扰件跳过、汇总字段、fail-fast 的 NOT-RUN 输出、目录/空目录的退出 2。改脚本后必须先跑它。

## 降级路径（环境不满足时怎么办）

- 无 Python 3（>=3.8）：本 harness 无法运行，如实告知并停在"spec 已写好、待环境"，**不得声称已回归通过**。
- 被测命令依赖第三方包：先把依赖装好再跑；装不上时把受影响用例标 SKIP 并在报告外明写"哪些判据未验"，不混进 PASS。
- spec 写错：执行器以 `SPEC-ERROR` 行 + 退出 2 给出可读原因，按提示修 spec，不猜。

## 红线

- 不编造通过数：报告里每个数字来自实跑，没跑的组写"未跑"。
- 破坏性用例只在有人值守时开；无人值守环境禁止 `--with-destructive`。
- 不在用例里硬编码本机绝对路径、会话 ID、特定项目名；路径用沙箱相对路径或 `${PY}` 占位。
- 夹具含禁词/密钥时依赖沙箱自清，不要改放到工作区"方便调试"。

# 字段取舍参考（field-recipes.md）

> 依据：智能体技能自进化与命名简介总报告 §7.5「字段取舍」、§7.6「规范硬约束」、
> §8.6「风险与异常样本」。判据来源分级：平台报错原文 > 全库实证 > 内部约定。

## 一、字段三档（报告 §7.5）

| 档位 | 字段 | 处理 |
|---|---|---|
| 核心 | `name`、`description` | 所有标准样本都保留，必填 |
| 可选 | `license`、`metadata`、`allowed-tools`、`user-invocable` | 确有需要才出现，不为凑字段堆砌 |
| 非标准 | `Output`、`Perguntar`、`Input`、`Triggers` | 仅个人仓库出现，跨平台移植性差，**不推荐照搬** |

非标准字段出现时的处置：移入正文（SKILL.md 的"参数/用法"章节），不留在 frontmatter。
`desc_check.py --file` 会对 `Output/Perguntar/Input/Triggers` 报 `FIELD-NONSTD` WARN。

## 二、name 硬约束（报告 §7.6）

| 判据 | 口径 | 来源 |
|---|---|---|
| 字符集 | 仅小写字母、数字、连字符；最长 64 字符 | 全库实证 27/27 |
| 目录名一致 | 与父目录名完全一致；目录为 kebab-case | 报告 §7.6 + 验收判据 §11 |
| 保留词 | 禁 `anthropic`、`claude` 及组合 | 报告 §7.6 |
| 文件名 | 固定 `SKILL.md`，大小写敏感 | 报告 §7.6 |
| XML 标签 | 禁 `<...>` 尖括号标签 | 报告 §7.6 |

对应脚本：`name_check.py` 的 `NAME-FORMAT`/`NAME-LENGTH`/`NAME-RESERVED`/`DIR-MISMATCH`
（`--dir-name` 传入目录名），`FILE-SAFETY`（`--file` 传入文件名）。

## 三、description 硬约束（报告 §7.6）

| 判据 | 口径 | 来源 |
|---|---|---|
| 必填非空 | 缺失或空白即 FAIL | 报告 §7.6 |
| 长度上限 | ≤1024 字符（展示截断 WARN 阈值 600 另算） | 报告 §7.6 |
| XML 标签 | 无 `<...>` 标签 | 报告 §7.6 |
| 双要素 | 同时写清"做什么"+"何时用"；含用户具体短语、文件类型、工具名；标注不适用场景 | 报告 §7.6 + §7.4 |

对应脚本：`desc_check.py` 的 `DESC-MISS`/`DESC-EMPTY`/`DESC-1024`/`DESC-XML`/`DESC-TRIGGER`/`DESC-BOUNDARY`。

## 四、两段式简介路由（报告 §7.4，分层产出见 §10.1.4）

| 层 | 产出 | 用途 | 脚本 |
|---|---|---|---|
| L1 卡片层 | 一句话 ≤40 字，动词开头 | 市场卡片/列表 | `desc_layers.py` |
| L2 详情层 | 能力句 + 触发句 + 边界句（三段式） | 详情页正文 | `desc_layers.py` |
| L3 检索层 | 术语轨 + 白话轨 + 触发短语 | 路由命中/GEO | `desc_layers.py` |

## 五、风险样本（报告 §8.6）

- **折叠块简介**（`description: >`）：依赖解析器正确处理多行，落盘前须在目标运行时验证展开结果——`desc_check.py` 报 `DESC-FOLDED` WARN。
- **简介过长**：能力清单和触发短语要收敛，实现细节放正文；过长挤压路由匹配。
- **非标准字段**：见本文第一节。
- **高星不等于机制可信**：停更半年以上仓库只借鉴结构和提示词，不作生产底座。

## 六、检查入口

```bash
python scripts/name_check.py --name my-skill --dir-name my-skill --desc "简介…"
python scripts/desc_check.py --file SKILL.md
python scripts/desc_layers.py --file SKILL.md
```

判级口径：核心字段缺失 = FAIL；非标准字段/折叠块 = WARN；保留词/目录不一致/XML 标签/超 1024 = FAIL。

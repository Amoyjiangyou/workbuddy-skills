---
name: source-reliability
display_name: "证据采信分级"
display_name_en: "Evidence Credibility Grading"
description: "码道出品，出证据分级台账：一条信息能不能坐实看四要素——可溯源到原文、出处明确、可独立复核、时效标注；引文逐字校验、同源不重复计数、冲突双列并陈、时效只报差值，测完成色贴 verified/sampled/inferred 标签。当用户说「这条信息可信吗」「核一下引用出处」「给结论分级挂台账」时使用。辟谣结论与真伪裁决不构成本技能边界，只管证据成色与可追溯性，帮你把「可信吗」变成有依据的分级。"
description_zh: "码道出品：证据四要素分级 verified/sampled/inferred，引文逐字校验+同源计数+冲突双列，出台账。"
description_en: "Madao release: grade evidence on four elements into verified/sampled/inferred, with verbatim quote checks, same-source dedup and conflict pairing."
category: research
version: 2.2.1
author: "厦门牌酱油"
allowed-tools: Read, Write, Edit, Bash
examples_zh: ["这个网站能信吗", "这条评价能不能当证据", "这两条算不算独立来源"]
examples_en: ["Can this website be trusted", "Can this review count as evidence", "Do these count as independent sources"]
agent_created: true
---

# 证据采信分级

## 判什么

**判一条信息的成色，不判网站可信度。**

把"这个网站能不能采"换成"这条信息够不够格坐实结论"。开放所有网站后，任何来源都可能有用——但只有够格的信息才能写进结论。

一句话：**来源不限，证据分级。**

## 四要素：怎么测成色

四样全齐才能坐实（判据表见 `references/criteria.md`）：

1. **可回溯**——能打开候选 URL，看到原文。
2. **逐条日期**——信息自带的日期，**不是**页面更新日，更不是采集日。
3. **可归属含病灶**——说得出发布者／当事人身份，还有具体缺陷描述，不是笼统一句"质量差"。
4. **非二手**——第一现场，不是转载洗稿。

## 封顶规则（命中任一条，封顶 sampled）

### 两个滑倒点

- **采集日当信息日期** → 会把缺日期的聚合页误升成 verified。
- **通名不认品种** → 证据里只有"猕猴桃"没有"周至徐香"全名限定词，不能认作该品种，降为 sampled。
- **域名合规 ≠ 内容坐实** → 弱锚（缺逐条日期的聚合页）即使站点再权威也不坐实。

### 引文逐字核验（v2.2.0）

record 给了 `quote` 就必须过这一关（原文取 `source_text`，没有则回退 `text`）：

| 引文状态 | 判据 | 结果 |
|---|---|---|
| `verified` | 引文是原文的**连续子串**（空白折叠后） | 通过，返回起止 `offset` |
| `ellipsis_stitch` | 引文含 `...`/`…` 省略号 | 拼接不算逐字，封顶 sampled |
| `mismatch` | 不是连续子串（改写/近似） | 封顶 sampled，附 `similarity` |
| `no_source_text` | 给了引文却无原文可核 | 封顶 sampled |

## 同源独立计数（v2.2.0）

"三家都这么说"可能只是三家转载同一通稿。批量记录按 `claim` 分组后：

- **同源判据**：同 host、相同非空 `quote`、相同非空 `text`，任一满足即并入同一簇。
- **独立源数** = 含可回溯 URL 的簇数。
- 独立源 ≥ 2 → `multi-source`（才可称多方印证）；= 1 → `single-origin`（不许称多方印证）；= 0 → `no-url`。
- 未给 `claim` 的记录各自成组、标 `unclaimed`，不做同源/冲突判定。

## 冲突与时效（v2.2.0）

- **冲突**：同一 `claim` 内 `value` 不同 → `conflict`，把各值与来源 id **双列摆出**，不自动采信任何一方。
- **时效**：`item_date` 与 `collected_date` 都给了就报 `age_days`（只报差值，**不设硬阈值**）；`item_date` 晚于采集日 → `date_anomaly`。

## 测完成色，贴标签

三级不是能力高低，是**这条信息能被用在哪**：

- `verified`：四要素齐，可直接写进结论。
- `sampled`：部分要素，仅作旁证，不许当事实写。
- `inferred`：只是线索——**不许据此下结论，也不许据此实施动作**。

输出每条带 `[verified|sampled|inferred]` 前缀和一句理由，不许越级书写。

## 一条 record 一个断言

复合信息先拆编号：一条 record 只带一个 `claim`、一个 `value`。这样同源计数与冲突检测才有意义；混着写会把两条断言互相污染。

## 强源弱源（参考，不是规则）

- **强源**：消费者投诉平台（黑猫、消费保）——天然带日期、投诉人、具体病灶，非二手第一现场，适合 bad 类证据。
- **中等源**：政府／机构公告（发改委价格等）——日期机构齐全，注意批发／零售口径别混。
- **弱源**：电商评价聚合页、比价站、百科——缺逐条日期或二手，只能 sampled。

这是项目经验，不是平台规则——换领域要重审。别拿这份清单当免检牌。

## 动手顺序

```
1. 打开 URL，确认能回溯原文
2. 逐条提取信息自带日期（不是采集日/更新日）
3. 确认发布者身份与具体缺陷描述
4. 判断是否第一现场、是否被洗稿
5. 引文逐字核对原文（含省略号=拼接；改写=不过）
6. 同 claim 分组：数独立源、看 value 是否冲突
7. 核对通名限定词是否齐全
8. 综合四要素 + 封顶规则，给等级和一句理由
9. 输出带 [verified|sampled|inferred] 前缀，不越级
```

## 脚本用法

```bash
python scripts/grade_source.py --input records.json            # 逐条判定 + claim 组级提示 + 汇总
python scripts/grade_source.py --input records.json --detail   # 再列缺失要素、引文偏移、时效
python scripts/grade_source.py --input records.json --json out.json      # 落盘 results+claims+summary
python scripts/grade_source.py --input records.json --ledger out.csv     # 出证据台账 CSV
```

退出码：`0` = 跑完（分级本身不是错误）；`2` = 输入不可读。

record 字段见脚本头部 docstring：必需 `id/url/item_date/author/flaw/repost`；可选 `cultivar/text/quote/source_text/claim/value/collected_date`。

## 边界

- 只判证据够不够格，**不替你采数据、不联网、不判网站信誉**。
- 不替领域专家断真伪（价格对不对、品种对不对由领域口径定，这里只判证据成色）。
- 脚本是确定性规则，拿不准的交给人工复核，不猜。

## 资源

- `references/criteria.md`：四要素判据表、三级定义、封顶规则、同源/冲突/时效细则、强弱源清单、输出模板。
- `scripts/grade_source.py`：证据采信分级器（v2.2.0）：四要素打分 + 引文逐字核验 + 同源独立计数 + 冲突/时效 + JSON/CSV 台账。
- `test/selftest.py`：沙盘自检 **21 条**断言，`python test/selftest.py` 全过打 `21/21 PASS`。改脚本后必须先跑它。钉死的坑：两个滑倒点、占位名、笼统病灶、转载降级、引文命中/省略号/改写/无原文、同源三类、冲突、时效与 date_anomaly、未给 claim 不误报、台账列与行数。

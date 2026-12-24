---
name: proof-reconcile
display_name: "素材授权审计官 · 图片有没有授权"
display_name_en: "Proof Auditor · Is This Image Licensed"
description: "码道出品，出授权审计台账与四档结论单：交付前把台账、实盘、凭证三方对账——sha256 逐字节核机器指纹、条款出处逐条挂，再判许可支不支持这个用途，每件给结论、缺口与补救。当用户说「这些图片有没有授权」「交付前审一遍素材」「这个许可能不能商用」时使用。不出具法律意见、不冒充权利人确认，判不了如实标需持牌复核。"
description_zh: "码道出品：台账/实盘/凭证三方 sha256 对账+许可判定，四档结论单，机器指纹与条款出处说话。"
description_en: "Madao release: reconcile ledger, disk and proof with sha256 byte-level evidence, then judge whether the license covers the use; four-tier conclusion sheet."
category: compliance
version: 2.3.2
author: "厦门牌酱油"
allowed-tools: Read, Write, Edit, Bash
examples_zh: ["图片有没有授权", "这张图能不能商用、缺什么授权去哪补", "付费图库订阅到期了还能用吗"]
examples_en: ["Is this image licensed", "Can I use this commercially and what license is missing", "Can I keep using stock assets after the subscription ends"]
agent_created: true
---

# 台账实盘凭证三方对账

## 要证明什么

**证明"台账说的""盘上放的""凭证写的"是同一个东西，且授权合法。**

三类对象：

- **台账**（如 `photos.json`）：文件名、sha256、license、sourceUrl、author。
- **实盘**：真实落在磁盘上的图片／字体。
- **凭证文本**（`proof/*.txt`）：来源页、作者、许可、目标资源与 sha16。

任何一处对不上都是交付风险。但对不上不止一种——**八类判定是八种病，每条只落一病，不能用一副药**。

## 八类判定，各自有药

跑 `scripts/audit_proofs.py` 之前，先知道自己在找什么。每条按优先级只落一病（实盘缺失 > 无凭证 > 凭证缺指纹 > 台账缺指纹 > 陈旧/漂移/一致——实物没了是更根本的病，先报）：

| 判定 | 病 | 药 |
|------|---|---|
| **一致** | 没病：证内 sha16 == 实盘 == 台账 | 过 |
| **陈旧** | 图换了凭证没换：证内 sha16 指向旧图 | 改 proof 文本，不动台账 |
| **漂移** | 凭证指错图：cut 图挂了 hero 的证 | 为该资源新建专属凭证 |
| **无凭证** | 找不到对应 proof | 补凭证或登记豁免 |
| **凭证缺指纹** | proof 存在但没有 sha16 | 补指纹再验，缺指纹不许 PASS |
| **实盘缺失** | 盘上找不到该文件（被删/路径错） | 找回文件或改台账——盘上没东西不许对账全绿 |
| **台账缺指纹** | 台账条目没有 sha256 字段 | 补台账字段 |
| **台账残条** | 台账条目连 file 字段都没有 | 修台账——残条必须进报告，不许静默跳过 |

**台账字段和 proof 解析是两回事。** 台账的 `licenseProof`／`sourcePage` 本就指向自身真源。"漂移"只发生在 proof 解析层——别因为 proof 回落就去改台账，那会改错地方。

## 诊断前先摸清约定，别被工具带沟里

**命名约定要归纳，不要硬编码。** 常见 `<id>.txt`=hero、`<id>-cut.txt`=cut、`<id>-season.txt`=season。写验证脚本前先用现盘文件名归纳规则——换项目规则就变。

**URL 正则要在半角括号处正确截断。** 曾有验证脚本在 `)` 处误截 URL，导致多条"陈旧"假阳性。**报 FAIL 先怀疑正则，再怀疑文件。**

**换图没换凭证 ≠ 图是禁项。** 曾有两张图被误判为 BY-SA 禁项原图，实盘其实是 Pexels——禁项只出现在旧 proof 文本里。**先看实盘，再定性。**

禁项扫描（BY-SA、CC BY-NC 等按项目清单）虽然单独跑，但它是**凭证文本的质量问题**，与八类判定平行——它不是第九种病。

## 第二层：许可支不支持这个用途

物证对账只回答"是不是同一件东西"，回答不了"能不能商用"。许可判定不走模型推理，走 `scripts/license_profile.py` 的封闭事实表，每条带条款出处：

| 轴 | 取值 | 例 |
|---|---|---|
| 商用 commercial | yes / no | CC BY-NC → no |
| 署名 attribution | required / not-required | CC BY → required |
| 改编 derivative | allowed / prohibited | CC BY-ND → prohibited |
| 传染 share_alike | true / false | CC BY-SA → true |

**按族 + 标记识别，不穷举版本**：含 NC 禁商用、含 ND 禁改编、含 SA 传染。SPDX 官方 ID（`CC-BY-NC-4.0`、`OFL-1.1`、`Apache-2.0`，CC 系共 55 条）的版本号与地区变体（-AT/-AU/-DE/-IGO/-NL/-US）一律归族——判定不因版本而变。识别不了 → UNKNOWN，交人工，**不臆测**。

**用途决定答案**：同一张 CC BY-NC，`--use editorial`（新闻/评论/教学）通过，`--use commercial` 直接 ❌。不问用途就判"能用"就是错判——编辑素材被拿去做广告，正是索赔最集中的形态。

**授权链只认两处**：权利人页或官方经销商页。聚合站、搬运号、网盘、素材合集标注的"免费商用"不是授权。`--source` 做交叉校验：凭证许可与来源平台默认授权对商用结论相反 → CONFLICT；同为可商用只是义务不同 → 只提示，不降档。

`--risk` 出客户必须知情的收费风险：订阅期与永久授权的区别、发行量上限（常见 50 万份）、扩展授权加价、转售禁令、署名义务、AI 训练排除、肖像与商标不在版权授权内。

## 交付：四档结论单

`scripts/conclusion_sheet.py` 把物证环与许可环合成一张能交出去的单子，一票否决顺序 ❌ > ❓ > ⚠️ > ✅：

| 档 | 含义 | 典型 |
|---|---|---|
| ✅ 可交付 | 三方指纹一致 + 许可支持该用途 + 授权链成立 | — |
| ⚠️ 需处理 | 改凭证/台账能修，实物不用动 | 陈旧、缺指纹、未登记来源页 |
| ❌ 不可用 | 无凭证、漂移、禁项、过期、许可禁商用 | CC BY-NC 用于商用 |
| ❓ 需人工确认 | 机器不臆测 | 许可未登记、来源与许可矛盾、残条 |

每行两列而不是一句"补凭证"：**缺口**（缺哪种权利、断在哪一环）＋ **补救**（改什么、去哪补、费用形态）。附「客户知情」节：按涉及许可汇总收费陷阱，并给判赔量级参考（单张摄影作品中位数约 800 元、区间 300–4000 元，北京互联网法院 2020 调研；调解常按图片市场许可费定；CC 违约以禁令与违约金为主，损害赔偿常因难以证明损害被驳回）。判赔数字必须带出处，无官方出处的区间不得写进单子。

**只打红叉的报告是废纸**——客户拿到"缺东西"三个字没法行动，得能照着补齐。

## 台账：没有也得能开工

`scripts/ledger_draft.py --assets 实盘 --proofs 凭证` 从零反推台账初稿：文件名与 sha16 自动算，同名凭证直接填 proof_ref 并当场比对指纹（一致／不符／无凭证三态），要素（许可/来源/到期）留 `[MISSING]` 交人工。`--merge 现有台账.json` 只填空，且**人工核过的授权信息优先**——指纹是唯一例外，恒以实盘现算为准，手抄的旧值会被覆盖。

## 治病：换证

- 陈旧／禁项：改 proof 文本，让 target／来源页／作者／授权／sha16 指向实盘真源。
- 漂移：新建该资源专属 proof。
- **改前备份**到 `docs/_过程/proof-swap/*.bak-<时间戳>-<id>.txt`。
- **换证只动 proof 文件**——不动台账、不动图片。

## 谁来做，决定结论可不可信

**换证人自核不算。** 独立复核必须由**没参与换证的一方**重跑对账脚本。输出必须给出：陈旧数、漂移数、无凭证清单、目标复核通过数、禁项残留数。

本技能不判断图片内容真的有没有授权——只看凭证文本与哈希；凭证文本本身是否真实，还得人工核来源页。

## 动手顺序

```
1. 建账：台账还没有就先跑 ledger_draft.py 出初稿，补 [MISSING]
2. 现跑核盘面：读台账、扫实盘算 sha16、读所有 proof（不信任何自述）
3. 逐条落病：证内==实盘→一致 / 证内能在台账找到旧值→陈旧 / proof指向别处→漂移 / 无proof→无凭证
4. 禁项扫描：命中优先处理，但它是凭证文本质量问题，与八类判定平行
5. 许可环：判用途支持性 + 授权链交叉校验（用途先问清，再查许可）
6. 出结论单：--use commercial|editorial，逐件给缺口与补救
7. 换证：只动 proof，改前备份
8. 独立复核：换证人以外的一方重跑，--record 留痕
```

## 错误码

| 退出码 | 含义 |
|---|---|
| 0 | 八类硬伤全为零 + 无禁项残留 |
| 1 | 存在硬伤：任一判定非零或禁项残留 |
| 2 | 用法/路径错误：台账、实盘目录、凭证目录不存在（干净中文报错，不甩 traceback） |

结论单：0 = 全部可交付；1 = 存在非可交付项；2 = 输入错误。台账草稿：0 = 生成成功；2 = 路径/格式错误。特征库：0 = 查表成功；1 = 识别不了（UNKNOWN，须人工确认）；2 = 用法错误。

## 资源

- `scripts/audit_proofs.py`：三方对账器，`--ledger 台账.json --assets 实盘目录 --proofs 凭证目录 [--ban 禁项...] [--sha-bytes 16] [--detail] [--as-of YYYY-MM-DD] [--record 留痕.json --runner 名字]`。八类判定每条只落一病，`--detail` 逐文件列三方指纹，`--record` 落复核留痕（时间/运行者/分类/指纹）。
- `scripts/license_profile.py`：版权特征库。`--license "CC BY-NC 4.0" [--use commercial|editorial|commercial-derivative|personal] [--source URL] [--risk]`，或 `--table` 看全表、`--sources` 看已知来源平台与授权链层级。判定附条款出处，识别不了退 UNKNOWN。
- `scripts/conclusion_sheet.py`：授权结论单，`--out 结论单.md [--csv 结论单.csv] [--use ...] [--runner 名字]`。四档结论 + 缺口 + 补救 + 客户知情节，证据源与对账器同源（复用同一 reconcile）。
- `scripts/ledger_draft.py`：台账草稿生成器，`--assets 实盘 --proofs 凭证 [--out 台账草稿.json] [--merge 现有台账.json]`。从零建账，人工项留 `[MISSING]`。
- `references/copyright-model.md`：版权判定六层模型（权利分层/用途分层/限制四维/义务类型/违约与侵权/授权链）+ 实证依据（CC 判例、中国判赔量级、视觉中国案、SPDX 与 choosealicense 元数据来源）。
- `test/selftest.py`：沙盘自检 28 条断言，`python test/selftest.py` 全过打 `28/28 PASS`，改脚本后先跑它。钉死的坑：台账大写回归、缺指纹凭证、实盘缺失与台账缺指纹单列、台账残条、三处路径缺失退出 2、八类混合各归其位、小写禁项、全角冒号、许可行整行解析、SPDX 归族、禁商用压过物证全绿、编辑用途放行、义务差异不降档、无来源页降 ⚠️、许可未登记降 ❓、草稿三态、merge 人工值优先、风险节完整。

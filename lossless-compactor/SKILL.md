---
name: lossless-compactor
display_name: "数据件压缩法医 · 压缩后怎么证明数据没被改"
display_name_en: "Data Autopsist · Prove Nothing Changed After Minify"
description: "码道出品，产出压缩数据件与三证验证报告：.js/.json 无损紧凑化，deep equal、剥空白逐字节、数字 token 多重集三证齐全的校验闭环才落盘，真实样本实测省 27.8%–45.9%，已压缩文件自动换档兜底，另配两向重放防意外。当用户说「这个 JSON 太大了」「压缩后怎么证明没被改」「批量压这批数据件」时使用。有损压缩、业务语义改动不构成交付，帮你证明「真没改」而不是「能过就行」。"
description_zh: "码道出品：.js/.json 无损紧凑化+三证校验闭环，实测省 27.8%–45.9%，压完自带机器证据。"
description_en: "Madao release: lossless minify .js/.json with a three-proof verification loop (deep equal, byte-level whitespace strip, numeric token multiset); measured 27.8-45.9% savings."
category: development
version: 2.3.2
author: "厦门牌酱油"
allowed-tools: Read, Write, Edit, Bash
examples_zh: ["压缩后怎么证明数据没变", "字节数一样但内容变了", "批量压缩这批数据件并给我交接台账"]
examples_en: ["How do I prove the data did not change after compression", "Same byte count but different content", "Batch-compact these data files and give me a handover ledger"]
agent_created: true
---

# 无损紧凑化与重放验证

## 一句话

省体积，但不许偷偷改数据。把 JSON 驱动的 `.js`／`.json` 数据件压到接近理论下限，同时拿证据证明：字节少了，数据一个没动。

**实测战绩**（真实样本，非构造夹具）：node-emoji 413KB 缩进件省 27.8%，corpora 15KB 省出 45.9%，countries 788KB 与 emoji-datasource 1.3MB 已压缩件自动降档词法兜底、二次压缩一字不动，ESM 样本干净拒绝。34 条自检全过 + 3 件真实样本回归常驻。

## 护城河：为什么市面上没有同类

技能市场同类（JSON 工具箱 / JSON 格式化工具 / JSON 校验格式化）都止步于"格式化、压缩、校验合法性"——**没有一家回答"压完之后，数据真的没被改吗"**。Codex / Claude 生态的压缩工具（如 tokentrimmer）只有"校验不过就放弃"，无证明链留档。本技能独有能力：

1. **证明链，不是口头保证**。三证递进怀疑：deep equal（键序/类型）→ 剥空白逐字节（等长替换现形）→ 数字 token 多重集（`1.40→1.4` 现形）。字节相等不算数，"山楂（药用）换成山楂（干制）"这类字节一模一样的偷改只有哈希和三证抓得住。
2. **不绿不落盘**。产物先写临时文件跑三证，任何 FAIL 原文件一个字节不动——失败安全，不存在"压到一半坏掉"的中间态。
3. **字面量零重写模式**。`1.40`/`1e3` 这类数字字面量文件在通用工具里"解析后归一"就毁了；词法模式一个字节不改写，把"压不了回滚"变成"可压"，auto 档自动降级。
4. **两向重放**。正向复现 + 反向幂等，连 `module.exports` 前缀都装得回去才算复现——单向验证会漏的方向这里补齐。
5. **防白压**。源债扫描器盯住生成器（下次重跑会不会把压缩打回原形），基线台账让交接有据可对——压缩的价值不止于这一次。

一句话：别的工具负责"压"，本技能负责"压了且拿得出机器证据"。

## 为什么单一证据不够

压缩本身只有一行——把 `indent=2` 换成 `separators=(',', ':')`。难的从来不是压，是**证明你没顺手动数据**。而常用的证据都会骗人：

- **字节数会骗人**。等长替换（"山楂（药用）"→"山楂（干制）"、"最甜"→"糖分高峰"）产生字节完全相同、哈希完全不同的两份文件。实战里 `archive-extra.js` 新旧两版都是 176,468 B，sha16 却是 `b71b1137e71d59cb` 和 `5daa3c1c462a12dd`。判"改没改"只用 sha16，禁用 `wc -c` 和行数。
- **三数会骗人**。三数（字节／行／sha16）只证明"件在盘、数一致"，不证明"内容合格"。曾出现 53 件全"已核"却没一件真签收。口头说"复核通过"不算签字。

所以三数只是动前基线，不是结论。结论要靠下面这条证明链。

## 三证：三个互补的怀疑

调用 `scripts/verify_compact.py OLD NEW`，先过**第 0 步预检**（文件存在、容量守卫、BOM 自动剥离、JSON 合法性、重复键告警——输入有问题就拦在三证门外，不甩 traceback），再跑三项；三项全绿才算无损。三项不是并列，是一条递进的怀疑：

1. **数据还是不是同一个**（deep equal）：规范化后比对两版数据对象，用 canonical `json.dumps(sort_keys=True)`。抓键顺序、类型差异。
2. **改动是不是只在空白层**（剥字符串外空白逐字节比对）：跳过字符串字面量外的所有空白，剩下的字节序列必须完全相同。
3. **数字字面有没有偷偷变**（数字 token 多重集）：在字符串外提取所有数字字面量，`Counter` 比对。专抓 `1.40→1.4`、`1e3→1000` 这类语义相等、字面量变了的漂移。

```
[0] 预检: OK
[1] deep equal        : PASS
[2] 剥空白逐字节      : PASS
[3] 数字 token 多重集 : PASS  (digits=1273)
OLD 246,184 B  NEW 175,621 B  省 70,563 B
```

任一 FAIL → 立即回滚（`cp NEW.bak NEW`），不带疑点继续。

**过关条件**：三证全绿。但这只证明"字节层没改数据"——如果原文件本身就写错了，三证照样 PASS。别拿这个文件当内容验收。

## 两档模式：数字字面量动不得的文件怎么压

`1.40`、`1e3` 这类字面量，走语义解析压缩必被归一成 `1.4`、`1000.0`——三证 [3] 抓住它，文件就只能回滚，等于"压不了"。解法不是放松证明，是换压缩方式：

| 模式 | 做法 | 代价 | 适用 |
|---|---|---|---|
| **parse** | `json.loads` 后紧凑重排 | 数字字面量被归一、`\uXXXX` 转义被还原 | 字面量干净的文件，最省 |
| **lex** | 词法级剥空白：只删字符串外空白，字面量一个字节不动 | 略大 | 含 `1.40`/`1e3`/重复键的文件 |
| **auto** | 先试 parse，三证不绿自动降档 lex | — | **默认** |

**判据一句话**：parse 压完三证不绿，不是文件的问题，是模式选错了——降 lex 重来，而不是放宽证明。

## 标准执行器：压完自带三证

手工"读现盘→剥前缀→loads→紧凑覆盖"四步容易漏步骤。`scripts/compact.py` 把整个动作收进一个带保险的执行器：

```bash
python scripts/compact.py IN                  # auto 模式，原地覆盖
python compact.py IN --mode lex               # 词法模式
python compact.py IN --backup                 # 动手前先存 IN.bak
python compact.py IN -o OUT                   # 写到别处，IN 不动
```

三道保险：① 产物先写临时文件、跑三证，**全绿才落盘**，任何 FAIL 原文件一个字节不动；② **前缀与分号原样保留**——`module.exports = ` 声明装回去，压完的 `.js` 还能 require，压完的 `.json` 还是合法 JSON；③ auto 模式 parse 不绿自动降 lex。

教训实例：早期流程剥前缀后直接覆盖自身，产物丢了 `module.exports` 声明——三证全绿也发现不了（比对时两边都剥前缀），直到 require 崩了才暴露。所以前缀保留现在由执行器保证，不靠手记。

## 三证之后还不放心：两向重放

只做"现盘→紧凑"一向不够。要以旧产物的数据为源重新紧凑化，看能否逐字节复现新文件（`scripts/roundtrip.py OLD NEW --mode` 与执行器同口径）。

实战中曾出现 881 B 的漂移，只跑一向会误判——单向的"通过"只是没朝那个方向看。**重放比的是整份文件**：连前缀声明都装得回去才算真复现。

**过关条件**：两向都能复现。这一步在脚本里是可选的，但在证明链里不是。

## 就算这次证明了，下次呢

两件事决定这次压缩会不会白做：

**生成器同步**。只改产物不改生成器，下次重跑会把压缩结果打回原形。反过来，产物手工改了但源没同步，跑生成器会丢内容。"生成器还紧不紧凑"不要靠记忆，跑 `scripts/scan_source_debt.py` 扫：py 生成器查 `separators`/`indent`，js 生成器查 `JSON.stringify` 形态，源债/存疑逐件列清单，`--ledger` 落台账（退出码 0=干净 / 1=有源债）。带 BOM 的生成器输出顺手修掉。

**基线留痕**。"字节/sha16/条数落盘留痕"也是口头步骤，跑 `scripts/baseline.py capture FILE --ledger 台账.json` 落台账，交接或复检时 `compare` 对账：sha16 变了=文件动过，配合三证判性质。批量压缩时 `batch_compact.py --ledger` 自动动前动后各记一代。

**体积预算**。两条线要分清：质量线是自设目标（如 1536 KiB），停手线是硬上限（如 1,559,000 B）。报余量只报"现余 = 停手线 − 当前字节"，**已经省下的字节是花掉的钱，不能重复计入余量**。

## 一批数据件怎么压

几十件数据件逐个手工压会漏步骤，跑 `scripts/batch_compact.py DIR --backup --ledger 台账.json`：单件保险与 compact.py 完全同源（三证不绿不落盘），坏件跳过不中断批次、原样不动，收官报告逐件列状态 + 汇总省字节。字面量件在批量里照常自动降档 lex。

## 动手顺序

懂了上面为什么，再看步骤就知道每步在防什么：

```
0. 预检：verify_compact.py 第 0 步（存在/容量/BOM/JSON 合法/重复键）先过
1. 基线：baseline.py capture FILE --ledger 台账.json（三数落盘，交接可对账）
2. 紧凑：compact.py --mode auto --backup（自带三证，不绿不落盘）
         一批件 → batch_compact.py DIR --backup --ledger
3. 三证：scripts/verify_compact.py OLD NEW → 含预检在内全绿
4. 两向：roundtrip.py OLD NEW --mode <执行器实际用的模式>
5. 源债：scan_source_debt.py <生成器目录> --ledger —— 别把"下次白压"留给下次
6. 交接：字节前→后 / 省多少 / 三证结论 / sha16 / 模式 / 源债清单 / 台账位置
```

## 错误码

| 退出码 | 含义 |
|---|---|
| 0 | 全过（三证全绿 / 已落盘） |
| 1 | 数据层 FAIL：JSON 非法、任一证 FAIL、无法无损紧凑（未写盘） |
| 2 | 用法/读取层：参数缺失、文件不存在、编码不识别、超过 `--max-mb` 容量上限 |

`--max-mb` 默认 256 MB——本工具全量内存处理，超大件先拆分，或显式调高并自担内存风险。

**形态边界**：模块声明只认 `module.exports` / `exports.default`（CJS）。ESM 形态（`export default`）**明确不支持**——真实仓库扫描 CJS 1057 / ESM 0，按实际工作流数据不做支持；遇到时预检报"JSON 非法"即停，不猜不改。

## 资源

- `scripts/compact.py`：标准执行器，`python compact.py IN [--mode auto|parse|lex] [--backup] [-o OUT]`。三道保险：先自证后落盘、前缀分号保留、auto 自动降档。
- `scripts/verify_compact.py`：三证重放验证器，`python verify_compact.py OLD NEW [--max-mb N]`。动手前先跑一次确认脚本可用。
- `scripts/roundtrip.py`：两向重放自动化，`python roundtrip.py OLD NEW [--mode parse|lex]`（正向复现 + 反向幂等）。SKILL.md 说的"两向都能复现"由它落地，不再是口头步骤。
- `scripts/batch_compact.py`：批量紧凑化，`python batch_compact.py DIR|FILE... [--mode auto] [--backup] [--ledger 台账.json]`。单件保险同源，坏件跳过不中断，收官汇总省字节。
- `scripts/scan_source_debt.py`：源债扫描器，`python scan_source_debt.py <目录或生成器文件> [--ledger 台账.json]`。py 查 separators/indent，js 查 stringify 形态，存疑不算债。
- `scripts/baseline.py`：基线台账，`python baseline.py capture FILE... --ledger 台账.json` / `python baseline.py compare 台账.json`。三数落盘留痕，对账报漂移。
- `test/selftest.py`：沙盘自检 34 条断言，`python test/selftest.py` 全过打 `34/34 PASS`。改脚本后必须先跑它。断言钉死的坑：等长替换、1.40→1.4、前缀 5 形态与三段切分、串内空白/数字、键序漂移、紧凑化不动点、参数缺失退出码、文件不存在/JSON 非法干净报错、BOM 剥离、重复键告警、lex 字面量保真、auto 自动降档、.js 前缀保留、容量守卫、源债 py/js 判定与台账、基线对账漂移、批量坏件不动好件照压与两代台账。
- `test/node-emoji-trimmed.json` / `test/npm-dist-trimmed.json` / `test/countries-index.mjs`：真实样本回归夹具（范例狩猎固化，来源与用途见 `test/PROVENANCE.md`）——缩进件钉 parse 省幅与报告真实性（曾抓到 old_b 读在写盘后的"永远省 0"bug）、npm dist 单行件钉 auto 转义漂移降档 lex 与二次压缩不动点、ESM 样本钉形态边界干净拒绝。

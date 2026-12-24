# 真实样本回归夹具（2026-12-14 范例狩猎固化）

来源与用途，改夹具前先读。三件都是真实字节，不是合成数据。

## node-emoji-trimmed.json（14,374 B，60 条元素）

- 来源: https://raw.githubusercontent.com/omnidan/node-emoji/master/lib/emoji.json
- 处理: 保留真实字节前缀，在第 60 个顶层元素后收口 + `\n]`（收口字符是唯一合成部分）
- 钉死: 缩进件 parse 模式省幅 > 0（应省约 3,920 B）；emoji/中文多字节内容三证全绿；
  原地覆盖后"省 N B"报告必须真实（曾抓到 old_b 读在写盘后的报告 bug）

## npm-dist-trimmed.json（42,437 B，100 条元素）

- 来源: https://cdn.jsdelivr.net/npm/emoji-datasource@15.1.2/emoji.json（npm dist 单行压缩件）
- 处理: 同上，第 100 个元素后收口 + `]`
- 钉死: auto 模式 parse 因 \uXXXX/代理对转义漂移三证不绿 → 自动降档 lex；
  lex 产物字面量零重写；已压缩件省 0 B 也必须落盘成功

## countries-index.mjs（44 B）

- 来源: https://raw.githubusercontent.com/mledoze/countries/master/index.mjs
- 钉死: ESM 形态干净拒绝——退出 1、"JSON 非法"行列定位、无 traceback（形态边界，
  真实仓库 2142 个 .js 全 CJS 1057 / ESM 0，ESM 支持明确不做）

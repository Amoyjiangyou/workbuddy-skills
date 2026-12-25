# 上架合规脱敏审计官 · source-scene-scrub

> 把从源项目改造来的技能 / 专家包，清到「换谁拿去都能当通用包用」；上架前再过一道合规补强自检。

- 版本：2.0.0
- 作者：码道
- 类别：security
- 触发词：包有没有脱敏干净 / 查一下源项目残留 / 把这个技能改成通用的 / 上架前体检一下 / 上架合规过一遍

---

## 一、它解决什么

一个从别人项目改造来的技能包，最容易残留三类**指认得出源项目**的痕迹。本技能把它们扫出来、分真假、按断言精确替换，并证明改写没把文件改坏：

| 类别 | 含义 | 例子 |
|---|---|---|
| 身份 | 指认源作者 / 源项目的标识 | 署名、代号、仓库名 |
| 场景 | 只在源业务成立的判据 / 术语 | 源项目专属业务词 |
| 数据 | 绑定源场景的默认规格 / 数字 | 默认尺寸、字节预算、计数 |

**判定口径一句话**：这个痕迹在通用交付包里是否同样成立？成立 → 公共知识，保留；不成立 → 源场景内容，处置。

**命中不等于该删**：扫描器只报命中，真假分流靠 `references/trace-taxonomy.md`；真残留 → 替换，假阳性 → 移出词表并保留，裁决保留 → 写理由（`audit-skip`）。

## 二、它不做什么（边界）

- **不出合规认证、不签放行**：合规补强只做发布前置自检，不是合规证明。完整 98 项工程纪律门禁在码道团 `gate_check.py`。
- **不做 A 类凭据判定 / 轮换**：token、私钥块、家目录归团内 `gate_check.py --check-secret`。补强程序只报凭据线索的数量与位置（不回显值），本技能默认词表只有 B 类三类。
- **不做横向指纹查重**（抄没抄）：归 `empirical-refactor-preflight/scripts/fingerprint_scan.py`。两者正交，都要跑。
- **不做整包结构体检、安全注入扫描**：各有专用工具。
- **不轮换凭据**：如扫到真实凭据，需人工到源头轮换，本技能只负责发现与清理包内痕迹。

## 三、目录结构

```
source-scene-scrub/
├── SKILL.md                          # 技能定义（字段 / 触发词 / 流程）
├── README.md                         # 本文件：制作与使用说明
├── publish-copy.md                   # 上架简介 + 示例词（Gate 6 签发件）
├── scripts/
│   ├── scan.py                       # 全包扫描器
│   └── apply.py                      # 带断言的替换执行器
├── templates/
│   ├── lexicon.example.json          # 词表模板（身份 / 场景 / 数据）
│   └── replace-plan.example.json     # 替换清单模板（替换[] + md5锚[]）
├── references/
│   ├── trace-taxonomy.md             # 三类判据 + 真假分流 + 五步流程
│   ├── pitfalls.md                   # 反面教材库（改脚本前必读）
│   └── report-template.md            # 脱敏排查报告模板
└── test/
    ├── selftest.py                   # 沙盘自检 26 断言
    ├── test_compliance_boost.py      # 合规补强自测 20 断言
    ├── ab_eval.py                    # H3 A/B 量化评测
    ├── convergence_spec.json         # 主收敛规格（4 类 × 8 规则 × 18 格）
    ├── compliance_boost_spec.json    # 合规补强收敛规格（4 类 × 8 规则 × 16 格）
    └── convergence_check.py          # 收敛验收器（按 asset 分派两份规格）
```

## 四、五分钟上手

```bash
# 1. 建词表（只放能指认源项目的词，主题词收进去会满屏假阳性）
cp templates/lexicon.example.json <工作区>/lexicon.json

# 2. 全包扫描
python scripts/scan.py --root <包根> --lexicon <工作区>/lexicon.json --out <工作区>/scan-report.json

# 3. 逐条过真假分流，按 templates/replace-plan.example.json 写替换清单（每处填 expect）

# 4. 先干跑（不写盘），确认命中数
python scripts/apply.py --root <包根> --plan <工作区>/plan.json --dry-run

# 5. 落盘（先全量校验 expect，失配则 0 文件写盘；通过才备份 + 替换 + 重算 md5 锚）
python scripts/apply.py --root <包根> --plan <工作区>/plan.json

# 6. 复检 + 独立复核（执行者 ≠ 复核者）
python scripts/scan.py --root <包根> --lexicon <工作区>/lexicon.json --out <工作区>/scan-report2.json
```

两个**人工闸口**不许吞：① 分类处置后停，等确认真假分流；② 替换落盘前停，等确认 dry-run 结果。

## 五、词表怎么写

`templates/lexicon.example.json` 三类数组：身份 / 场景 / 数据。要点：

- 只放**离开源项目就不成立**的词；通用术语放进去只会制造假阳性。
- 示例身份词用中性假词（`legacy-project-v12` / `legacy-author`），不放真实署名。
- 某词被判为假阳性 → 从词表移除，或在报告里标 `audit-skip` 并写理由，不要硬删文件。
- 隐私面默认不预置；确需扫描时另建一份词表，别和 B 类混用导致边界不清。

## 六、替换清单怎么写

`templates/replace-plan.example.json`：`替换[]` + `md5锚[]`，每处必须填 `expect`（预期命中数）。

- `apply.py` 先对**全部**条目校验 `expect`，任一失配 → 0 文件写盘（原子性）。
- 自动备份到 `<root>.bak-<时间戳>`；`--no-backup` 仅在明确需要时使用。
- 替换后重算 md5 锚，避免锚文件自指失效。
- `scripts/apply.py --report <落盘.json>` 记文件数 / 替换数 / 备份路径 / 锚重算结果，存工作区不混业务输出。

## 七、判据口径：命中 ≠ 该删

判据不是「值看起来随机」，而是「它能不能指认出源项目 / 源作者，或绑定某个源场景的默认规格」。详见 `references/trace-taxonomy.md`。

反面教材见 `references/pitfalls.md`：虾评 Skill「技能脱敏」众测 10+ 评测者真跑，暴露纯正则方案八宗罪（shebang 被破坏、坐标吃函数实参、中文吞整句、版本号误判、非 UTF-8 静默跳过、报告计数不符、复扫假安心等）。本技能因此用**精确串替换 + 命中数断言**，不用正则批量改写。

## 八、自检、收敛与迭代

```bash
python test/selftest.py            # 改脚本后必跑，26/26 PASS 才算没改坏
python test/convergence_check.py   # 确定性检查器的收敛验收，EXIT 0 = 收敛
python test/ab_eval.py --fixture <包根> --word <痕迹词>   # H3 A/B 量化
```

- 收敛：判据外置为词表 / 清单数据，脚本零硬编码规则；新增写法只改数据不改判据。负向自测（注入孤儿格 / 规则数上升 / 空 covers）3/3 能抓到。
- 校规一层：`references/` 根前缀化，一模式一文件；改完递增 `version` 并写变更说明，不破坏已有触发词。

## 九、优于裸模型的量化证据

`test/ab_eval.py` 在真实脱敏现场复跑：真值 16 处 / 7 文件，裸 grep 凭经验列 5 文件漏 2 处（87.5%），全包扫描 16/16（100%），三项 rubric 最弱项增益 100%（≥20% 达标）。人工凭记忆枚举必漏，确定性全包扫描不漏。

## 十、变更记录

| 版本 | 变更 |
|---|---|
| 2.0.0 | 命名签发改为「上架合规脱敏审计官」；新增合规补强程序（字段/结构/命名自检 + 凭据线索脱敏提示，互指 gate_check）；两份收敛规格 + 20 断言自测；已在安装侧唤起可能漂移 |
| 1.0.1 | 补齐交付配套件：README 制作说明、上架简介与示例词签发件、市场头像；技能逻辑未变 |
| 1.0.0 | 首版：B 类源痕迹扫描 + 带断言替换 + md5 锚 + 独立复核；A/B 与收敛关卡齐备 |

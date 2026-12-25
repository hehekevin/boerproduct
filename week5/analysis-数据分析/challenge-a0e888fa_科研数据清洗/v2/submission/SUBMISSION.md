# SUBMISSION — research-data-cleaner（challenge-a0e888fa 科研数据清洗与处理）

## 好任务

本题是一道「把清洗纪律写进机制」的作者型 Skill 题。评测方式决定了做法：评测器把 Skill 装到 `/skills/weekly-skill`，用固定案例 × 多次重复 ×（基础 / Skill 两条件）跑官方 Harness，运行期只有 `/input/case.json`、`task.md` 和数据文件，预算 64 次模型请求 / 900 秒，产物必须落到 `/app/output/result.json` 且带完整 output_contract、来源、不确定性与变更记录。

题面的真实难点不在「会写 pandas」，而在三点：

1. **输入形态是脏的**：已发表聚合表的转录件里显式注入了存储/编码故障（BOM、GBK、乱码、CRLF、乱列、缺失标记混用、单位写在表头或单元格里、千分位、`±` 统计对、`<LOD` 删失值、重复行、主键冲突、越界值），且规则散落在数据字典、表头和工单文本里。
2. **三个诱人但错误的动作被明令禁止**：不填补缺失/无效源值、不推断总体统计、没有质量金答案可抄（题面明说运行期没有 `quality-gold.md`）。所以「看起来合理」的均值填充、删重复、猜单位都必须被机制挡住。
3. **评分看可复核**：每个数字都要能从原值复算、每个改动都要有台账。靠模型逐格手改，规模一大就漏、就编、预算也不够。

## 好作品

交付一套纯 Python 3 标准库的五步确定性流水线（6 个脚本，`SKILL.md` ≤120 行），把「模型负责判断、脚本负责机械执行」拆开：

- **Step 0 `intake.py`**：先落 `result.json` 骨架（契约字段齐全），扫 `/input` 全部文件记 sha256；编码探测（UTF-16 BOM / UTF-8 BOM / UTF-8→GB18030→Big5→CP1252→Latin-1）并做乱码往返修复；分隔符嗅探（`, \t ; |`）；纯标准库解析 `.xlsx`（zip + XML）；抽取 `case.json` 内联 JSON 表；原始表逐字写入 `raw_snapshot.json`；`.xls`/PDF/图片等二进制只登记不解析。
- **Step 1 `rules.py`**：逐列给出 type、来源单位 → 目标单位、QC 界、缺失标记、主键。优先级 `--extra` > 字典/字段规则 > 表头单位 > 单元格单位字面量 > **登记 gap（不猜）**；字典单位作为目标单位、表头同量纲单位作为来源单位（真正做换算）；QC 界按同量纲换算到目标单位，不同量纲记 gap；工单自由文本只提取能严格解析的界/单位/哨兵/主键，并与字典条目合并。
- **Step 2 `clean.py`**：`Decimal` 精确换算并留 `trace{factor,offset,orig_values,new_values}`；缺失 4 分类（blank / coded_missing / not_detected / below_detection），`-999` 类哨兵只来自声明列表，原始 `"0"` 保持 0；`<x` 删失值保留前缀并同步换算；`±` 统计对、`1.2-3.4` 范围、千分位、全角负号、`×10^`、日期归一；按主键判重**只标不删**（完全重复 `duplicate_of`，同键不同值 `key_conflict`）；QC 越界**只标不改**；每个改动一条台账。
- **Step 3 `report.py`**：只从 `cleaned.json` 重算全部数字，写 `quality_report.json|md`；`claims` 每条带 `locator` 指向报告字段与 `evidence`；`uncertainties` 覆盖规则缺口、越界值、主键冲突、重复行、日期歧义、单位未定、数值列非数值文本、未解析出表。
- **Step 4 `verify.py`**：11 项独立重算机检（契约字段、状态、行守恒、无填补、台账 1:1、换算复算、QC 一致、报告一致、缺失分类合法、来源哈希与快照、有数据），`verdict` 定稿 `status`（PASS→complete，FAIL→partial，case 不可读→failed），并把失败项写进 `result.limits`。

配套：`README.md`（生态十项 + 4 条实测 exit 0 的自检清单）、`resources/result-schema.md`（结果结构、规则号、11 项机检）、`resources/extra-rules.template.json`、`examples/`（合成示例输入与实际跑出的产物，标注「示意，非正式答案」）。相对 v1（通用模板调 `build_skeleton/verify_check`，2,259 行真实引擎是死代码，且缺 `SUBMISSION.md`），v2 把真实引擎接进 SKILL.md 的每一步，脚本数 6 ≤ 8，包内文件均 UTF-8 文本。

## 好效果

**本地已测**（合成夹具，Python 3.13，Windows）：

- 自测套件 5 个场景、129 条断言全部通过：正常链（GBK CSV + XLSX + 内联 JSON 三张表）、`--extra` 补规则、BOM/分号/乱码修复/二进制跳过、无 `case.json`（exit 0 + `failed` + `U-intake-main`）、只有文本无数据表（exit 0 + `partial` + `limits` 有因 + 数字全 0）、`case.json` 非法（exit 0 + `failed`）。
- 关键行为逐项验证：5000 ng/mL → 5 mg/L（trace 0.001 可复算）；`<10` → `<0.01` 且 `missing_class=below_detection`；`-999`/`NA`/`ND`/空白各自归类且无值；真值 `0` 保持 0 且不算缺失；`60000` → `60` 越界只标不改；完全重复行标 `duplicate_of`；主键冲突两行都标 `key_conflict`；重跑幂等（台账不累积）。
- 规模与时间：3,000 行 × 7 列合成表全链路 6.6 秒完成，`verdict=PASS`，行数 3000→3000。
- 示例链 `examples/input` 五步实跑 `verdict=PASS`、`status=complete`，产物即 `examples/output`。

**对评分四维的落点**：

- 实际效果：`result.json` 契约字段齐、结构稳定；确定性脚本零模型请求，预算只花在必要判断上。
- 使用增益：相对「让模型逐格改表」的基线，同一输入 5 条命令产出可机器验证的清洗表、台账与报告，且 `uncertainties` 明示哪里需要人确认。
- 创新：11 项机检里的「台账与改动格 1:1 + 换算 trace 独立复算 + 原始 0 不判缺失」直接针对 LLM 清洗最常见的三类造假（漏记改动、编换算、把缺失写 0）。
- 可靠体验：退出码恒 0、失败也交付、负例诚实降级、脚本定位用校验式防空结果。

**诚实边界**：以上均为本地合成夹具实测结果，不代表平台白板成绩；本包没有做「可关闭开关」的消融两臂对照；`quality_report.md` 的指标口径是可复核的最小集合（行守恒、修正数、缺失/删失、越界、重复/冲突、观测范围），未做任何总体统计推断或填补演示。

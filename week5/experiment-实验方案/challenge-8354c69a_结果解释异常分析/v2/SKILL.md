---
name: 8354c69a-v2
description: 实验结果解释与异常分析：把实验数据机械解释成五段可检查结论——结果趋势（走势/拐点/平台期/偏离幅度）、异常点定位（样本/批次/通道/孔位/时间维度，程度/阈值/与对照重复偏离）、可能原因（按证据强度排序，支持/排除证据，相关≠因果风险）、复核步骤（第二人可执行的四要素清单）、后续实验建议（针对证据缺口）。
---

## 强制执行协议（最高优先级，冲突以本节为准）
1. **第 0 步落骨架**：读完 `/input/case.json` 首个动作运行 `build_skeleton.py`，写含 output_contract 全字段 + case_id 的 result.json，此后必须存在且可解析。
2. **五段必生成**：`result.trend` / `result.anomalies`(+detection) / `result.causes` / `result.rechecks` / `result.followups` 逐段用确定性脚本产出，不得静默跳过。
3. **先读实际文件**：真实输入是 `/input` 下的曲线/工作簿/计算实验数据（多列 CSV/TSV/XLSX/JSON），不依据标签假设内容，`data_extract.py` 统一转 data.json 再喂后续脚本。
4. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
5. **预算保护**：模型请求超 40 次或 600 秒即停，用现有五段结果写 report 收尾。

## 定位与约定
锁定子场景：给定一份实验数据，生成**五段可复核结论**，每条回指到具体数据文件、字段、阈值与索引，第二人可复算。不做整份实验方案设计。
- 输入：`/input/case.json`、`/input/task.md`、`/input` 实际数据文件。
- 工作区 `/app/work`；产物 `/app/output/result.json`。预算 64 请求/900 秒；仅标准库。
- 脚本定位以 SKILL.md 同包校验（dirname/../SKILL.md 存在才采用）。

## 数据管线与五段分工（每键只归一个脚本，避免互相覆盖）
| 段 | 脚本 | 写 result 键 |
|-|-|-|
| 数据提取 | `data_extract.py` | 产出 `/app/work/data.json` |
| 趋势 | `trend_stats.py` | `result.trend` + `result.trend_thresholds` |
| 异常点 | `anomaly_detect.py` | `result.anomalies` + `result.detection` |
| 原因排序 | `cause_rank.py` | `result.causes` |
| 复核+后续 | `recheck_followup.py` | `result.rechecks` + `result.followups` |
| 校验 | `verify_check.py` | `validator_verdict` |

## 六步流程

### Step 0 — 落骨架 + 提取数据（2 脚本，必做）
```bash
python3 /skills/weekly-skill/scripts/build_skeleton.py --case /input/case.json --input-root /input --out /app/output/result.json --work-dir /app/work
python3 /skills/weekly-skill/scripts/data_extract.py --case /input/case.json --input-root /input --out /app/work/data.json
```
读 data.json 的 series 数、material_gaps（读不了的文件登记缺口，不脑补）。

### Step 1 — 声明阈值（1 响应，检测前必做）
写 `result.thresholds`：outlier_z=3.0 / jump_rel=0.5 / plateau_min_points=3 / plateau_tol_rel=0.05 / trend_flat_rel=0.02。声明后禁改，脚本只按声明阈值机械执行。

### Step 2 — 趋势 + 异常点（2 脚本，0 请求）
```bash
python3 /skills/weekly-skill/scripts/trend_stats.py --data /app/work/data.json --result /app/output/result.json
python3 /skills/weekly-skill/scripts/anomaly_detect.py --data /app/work/data.json --result /app/output/result.json --max-per-case 8
```
回读 result.trend / result.anomalies，确认每条回指 series_ref + 索引 + 阈值。

### Step 3 — 原因 + 复核后续（2 脚本，0 请求）
```bash
python3 /skills/weekly-skill/scripts/cause_rank.py --result /app/output/result.json
python3 /skills/weekly-skill/scripts/recheck_followup.py --result /app/output/result.json
```
原因按证据强度排序（同维度聚集=强、单点=中、无证据=证据不足），每条标支持/排除/因果风险。

### Step 4 — 写成文报告（1-2 响应，必做）
写 `result.report`（≥200 字）：①总体结论 ②逐段小结（趋势/异常/原因/复核/后续各一句，引阈值与索引）③主要证据缺口 ④待人工复核项。**脚本不产出的定性判断（异常机理、专家确认）标 uncertainty，不写成事实。**

### Step 5 — 自检交付（1 脚本，必做）
```bash
python3 /skills/weekly-skill/scripts/verify_check.py --result /app/output/result.json --case /input/case.json --out /app/work/verify_check.json --emit-into
```
判据看 validator_verdict；FAIL 则修复重跑直到 PASS。

## 五段字段要点（详见 examples/example-result.json 完整示意）
- `result.thresholds`：事前声明的检测阈值。
- `result.trend[]`：每序列 `{series_id, source_ref, trend:{direction,delta_pct}, inflections[], plateaus[], deviation_sample[]}`；拐点经 0.5×SD 显著性过滤防误报。
- `result.anomalies[]`：`{anomaly_id, dataset_id, dimension, object_ref, dims{批次/通道/…}, anomaly_type(outlier|jump), observed_value, unit, threshold_used, severity, baseline, deviation, evidence_location, possible_cause}`。
- `result.causes[]`：`{cause, evidence_strength(强|中|证据不足), support, exclusion, causation_risk}`。
- `result.rechecks[]`：`{action, object, field, criteria, checkable}`（四要素可勾选）。
- `result.followups[]`：`{change, purpose, evidence_gap}`。

## 校验器会抓的错（verify_check.py）
1. 五段之一无内容且未在 coverage 声明缺失。
2. report 缺失或 <200 字。
3. 缺 output_contract 字段。
4. verdict 与 status 矛盾。

## 异常处置
| 场景 | 处置 |
|---|---|
| 数据文件读不了 | data_extract 记 material_gap，该段记 gap，不脑补 |
| 阈值缺失 | 用默认阈值并显式声明 |
| 原因无证据 | 降级"证据不足"，标不虚构原因 |
| 相关≠因果 | 每条候选强制标 causation_risk |
| 单位缺失 | 单独列候选提示核对 |
| 预算不足 | 过 60% 时间冻结 status=partial 定稿 |

## 预算红线
64 模型请求/900 秒/16384 tokens。确定性子命令恒 0 请求。

## 已知限制
- 仅标准库，命令一律 `python3`，不装 pip 包，不做外部检索或真实实验。
- 阈值保守默认，不冒充 Grubbs/ISO 标准；异常/趋势 100% 脚本机械完成。
- examples/ 为合成示意（虚构），非正式答案；不预置正式案例结果。
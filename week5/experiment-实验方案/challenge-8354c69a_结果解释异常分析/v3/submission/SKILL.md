---
name: 8354c69a-v3
description: 实验结果解释与异常分析：把实验数据机械解释成可复核结论——趋势与分组对比（配对差/丢一敏感性）、异常点（离群/跳变/饱和截顶/重复内偏离）、按证据强度排序的可能原因、四要素复核步骤、后续实验建议，并附实验方案/依据与风险/确认项三块。
---

## 强制执行协议（最高优先级，冲突以本节为准）
1. **第 0 步落骨架**：先跑 `build_skeleton.py` 写含 output_contract 全字段的 result.json（此后必须存在且可解析）。
2. **五段 + 三块必生成**：趋势 / 异常点 / 原因 / 复核 / 后续 + 方案 plan / 风险 risks / 确认项 confirmations，全由脚本机械产出，不得静默跳过。
3. **先读实际文件**：/input 下的宽表 CSV/多 sheet XLSX/.m/PDF 全部由 `data_extract.py` 统一成 data.json，不按标签猜内容。
4. **失败也交付**：任何中断都保留 result.json；脚本退出码恒 0，判据只看 `validator_verdict`。
5. **预算保护**：模型请求 > 40 或 > 600 秒即停，用已算出的结果写 report 收尾（status=partial）。
6. **不编造**：确认项一律「待人工确认」；n=1 明示不可判；相关≠因果每条候选必标。

## 定位与约定
给定实验数据（含原始读数/工作簿/脚本/论文），输出**可被第二人复算的解释结论**，每条回指文件、字段、阈值与索引。
- 输入 `/input/case.json` + `/input/task.md` + `/input` 实际数据文件；工作区 `/app/work`；产物 `/app/output/result.json`。
- 预算 64 请求 / 900 秒 / 16384 tokens；**仅 Python 3 标准库**，零外部依赖。
- 脚本定位：`dirname/../SKILL.md` 存在（同包校验）才采用；命令一律 `python3`。

## 管线分工（每个 result 键只归一个脚本）
| 段 | 脚本 | 产出 / 写的键 |
|-|-|-|
| 骨架 | `build_skeleton.py` | `result.json` 全字段骨架 + work/skill_marker.json |
| 提取 | `data_extract.py` | `work/data.json`；`result.material_gaps / data_flags / conflicts / source_summary` |
| 趋势+分组 | `trend_stats.py` | `result.trend / trend_thresholds / group_compare` |
| 异常点 | `anomaly_detect.py` | `result.anomalies / detection` |
| 原因 | `cause_rank.py` | `result.causes` |
| 复核+方案 | `recheck_followup.py` | `result.rechecks / followups / plan / risks / confirmations` |
| 校验 | `verify_check.py` | `validator_verdict / checks_passed / self_check`（12 条机检） |
| 两臂对照 | `examples/ablate_compare.py` | 不进主链：同输入完整臂 vs 仅均值基线 |

## 七步流程（全命令照抄即可）
```bash
S=/skills/weekly-skill/scripts; R=/app/output/result.json; W=/app/work/data.json
python3 $S/build_skeleton.py --case /input/case.json --input-root /input --out $R --work-dir /app/work
python3 $S/data_extract.py  --case /input/case.json --input-root /input --out $W --result $R
python3 $S/trend_stats.py   --data $W --result $R
python3 $S/anomaly_detect.py --data $W --result $R --max-per-case 8
python3 $S/cause_rank.py    --result $R
python3 $S/recheck_followup.py --result $R
python3 $S/verify_check.py  --result $R --case /input/case.json --data $W --out /app/work/verify_check.json --emit-into
```
- Step 1 阈值事前声明：`result.thresholds` 默认 `outlier_z 3.0 / jump_rel 0.5 / plateau_min_points 3 / plateau_tol_rel 0.05 / trend_flat_rel 0.02 / replicate_rel_dev 0.20`，声明后禁改（校验器比对两段 thresholds_used）。
- Step 2 看 `data.json`：series 数、shape（wide_column/long/xlsx/matlab/pdf）、`material_gaps` 与 `conflicts`；提取不了的文件只登记缺口。
- Step 4 写 `result.report`（去空白 ≥200 字）：①总体结论 ②趋势与分组（引阈值/区组数/配对差）③异常点（引 anomaly_id 与索引）④原因候选（引 cause_id 与证据强度）⑤复核与后续 ⑥缺口、冲突、n=1 声明与待专家确认项。定性归因标 uncertainty，不写成事实。
- Step 5 把 `status`、`result.verdict` 改成一致（有结论=complete，否则 partial），跑 verify_check；FAIL 修到 PASS（判据只看 `validator_verdict`）。
- Step 6 可选：`python3 /skills/weekly-skill/examples/ablate_compare.py --case /input/case.json --input-root /input --out /app/work/ablation.json`。

## 关键字段（完整示意见 examples/example-result.json，合成虚构）
- `anomalies[]`：`{anomaly_id, dataset_id, dimension, object_ref, dims{…}, anomaly_type, observed_value, unit, threshold_used, severity, baseline, deviation, evidence_location, possible_cause}`
  - `anomaly_type`：`outlier | jump | saturation | replicate_deviation | plateau(仅背景统计)`。
  - `saturation`：最大值连续 ≥3 次（`max_plateau_min_points`）或触常见上限常量 {100,1,255,1023,4095,65535}（`cap_constant`）→ 先当数据层截顶候选。
  - `replicate_deviation`：同单元（除 replicate 外其余维度全同）重复数 ≥2，偏离同单元均值 > `replicate_rel_dev`。
- `detection`：`anomalies_detected_total / anomalies_reported / anomaly_types / thresholds_used / per_dataset[].stats{replicate_coverage, dim_levels}`（无重复维或全 n=1 时 note 写明不可判；dim_levels=1 的恒定维不计入聚集原因）。
- `group_compare[]`：`{series_id, factor, blocked_by, nesting_note, group_summary, comparisons[], group_outliers[]}`；因子只取设计维（estimator/group/batch/channel/site/split/seed 按优先级），区组只取与因子交叉的维度（≥1 个块同时含两水平）；有区组 → `paired_diffs / n_blocks / mean_paired_diff / wins / direction / drop_one_range / drop_one_stable`；无区组 → `means / n / note`（不能排除构成差异）；候选区组与因子嵌套（如 sample 只属一个 batch）→ `blocked_by=None` + note 写明嵌套；0 可配对区组 → `direction=无可配对区组` + note；只有单位维（sample 每水平 n=1）→ 仅 group_summary + note，不出 comparisons。
- `conflicts[]`（双列来源+判定）：`unit_within_series | unit_across_sources | value_across_sources | paper_vs_data`，每条 `{type,item,source_a,value_a,source_b,value_b,criterion,verdict}`。
- `causes[]`：`{cause_id, cause, evidence_strength(强|中|证据不足), support, exclusion, causation_risk, evidence_refs, source_rule}`。
- `rechecks[]`：`{recheck_id, action, object, field, criteria, checkable, priority, kind}`（四要素齐全即第二人可照做）；`followups[]`：`{change, purpose, evidence_gap}`。
- 三块：`plan{objective, hypothesis[], variables{independent,dependent,controlled}, controls[], steps[], parameters[], resources[], readout_criteria[]}`；`risks[]{risk,source,severity,mitigation}`；`confirmations{safety, ethics, equipment_availability, expert_confirmation}`（一律写「待人工确认」+ 原因）。

## 校验器 12 条（verify_check.py，判据在 JSON）
`five_segments` 五段覆盖 · `report_len` 报告≥200 字 · `contract_fields` 契约字段 · `status_verdict` 结论与状态一致 ·
`thresholds_declared` 阈值已声明且两段口径一致 · `anomaly_traceability` 异常点回指 series+索引且在 n 内 ·
`conflict_two_sided` 冲突双列来源 · `n1_declared` 弱重复序列明示 n=1 · `saturation_marked` 饱和点必有饱和/截顶候选 ·
`group_basis` 组间结论有分组依据 · `recheck_four_elements` 复核四要素+后续三要素 · `gap_and_flag_sync` 缺口/单位冲突登记与提取层同步。

## 异常处置
| 场景 | 处置 |
|---|---|
| 坏 xlsx / 空 csv / .xls 等不支持的格式 | `data_extract` 记 material_gap（含原因），不崩、不脑补 |
| PDF 无文本层（扫描件/CID） | 记 gap「pdf 无可提取文本层」，不编造正文 |
| 同名测度跨来源单位/数值不同 | 写 `conflicts`，`causes` 出「来源/口径冲突」候选，未核清前不混用 |
| 出现饱和平台或上限常量 | 出 `saturation` 异常 + 「读数饱和/截顶」强候选 + 量程复核项 |
| 无重复维 / 全 n=1 | `replicate_coverage.note` 写不可判；recheck 出「确认 n=1 状态」；report/unverifiable 明示 |
| 组间方向随区组翻转 / 0 可配对区组 | 只报 `方向不一致`/`无可配对区组`，不声称总体效应 |
| 因子与区组嵌套（sample 只属一个 batch）/ 仅单位维 | 不强行配对：退化合并均值并在 note 写明嵌套，或只出组汇总；无区组比较在 causes 按 (因子,对,口径) 聚合 |
| 无任何异常 | 原因降级「无显著异常（读数在声明阈值内）」证据不足，不虚构 |
| 预算过半 | 停止新调用，用已有结果写 report，`status=partial` |

## 已知限制
- 仅标准库；不做显著性检验（只给配对胜场、丢一敏感性与 z 值）、不做外部检索、不做真实实验。
- 阈值是保守默认，不冒充 Grubbs/ISO 标准；饱和上限常量仅 6 个常见值；PDF 取文只支持未加密文本层。
- `examples/` 全部为合成示意（虚构），非正式答案；不预置任何真实案例结果。

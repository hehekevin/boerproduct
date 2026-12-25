# 规则（references/rules.md）— v3

## 核心原则（不可违反）
1. **五段 + 三块必生成**：趋势 / 异常点 / 可能原因 / 复核步骤 / 后续实验建议，外加 方案 plan / 依据与风险 risks / 确认项 confirmations，全部由确定性脚本产出，缺一即 FAIL。
2. **先读实际文件**：宽表 CSV、多 sheet XLSX（逐 sheet）、MATLAB `.m`（矩阵/向量/范围/标量参数/函数调用）、PDF 文本层（数字+单位 facts）统一进 `work/data.json`；`/input/case.json` 本体与 `task.md` 不计为数据文件；读不了的登记 material_gap，不按文件名猜内容。
3. **阈值事前声明**：检测前写定 `result.thresholds`（默认 outlier_z 3.0 / jump_rel 0.5 / plateau_min_points 3 / plateau_tol_rel 0.05 / trend_flat_rel 0.02 / replicate_rel_dev 0.20），声明后禁改；校验器比对 trend_thresholds 与 detection.thresholds_used。
4. **每条结论回指**：趋势回指 series_id + 索引 + 阈值；异常回指 dataset_id + `evidence_location`（record 索引必须在 n 内）；原因回指 `evidence_refs`；复核回指异常/冲突/缺口对象。
5. **脚本先行**：确定性脚本恒 0 模型请求；模型只补 `result.report` 与定性判断（标 uncertainty）。
6. **不编造**：确认项一律「待人工确认」并写明脚本不能代替的原因；n=1 明示不可判；每条原因强制 `causation_risk`。

## 判定口径

### 数据提取（data_extract.py → data/extract@3）
- 长表：维度列（sample/batch/channel/well/time/split/estimator/seed/group/trace/site/replicate + 低基数文本列）+ 每个数值列一条 series。
- 宽表：多数值列且除时间轴外无其它分组维度 → `shape=wide_column`，每列一条 series，记录带 `trace=列名`（时间轴列另带 `time`）；数值列 >400 截断并记 `series_truncated`。
- XLSX：按 `workbook.xml` + rels 取全部 sheet 名与顺序，稀疏单元格按列号落位（`t="s"` 共享串、`t="inlineStr"`、`t="b"`）。
- 单位：列名括号/后缀单位（`force (N)`、`yield_pct` 不识别为 `%`），或独立 unit 列；同列多单位 → `unit="a|b"` + `unit_conflict` flag + `conflicts(unit_within_series)`。
- PDF：纯标准库 zlib 解流 + `Tj/TJ` 取文；无 `BT/Tj`（扫描件/CID）→ gap「pdf 无可提取文本层」。
- 冲突识别（双列来源 + 判定，机械规则）：`unit_within_series` / `unit_across_sources` / `value_across_sources`（同名测度等单位等长，逐点最大相对差 > 1e-6）/ `paper_vs_data`（论文上下文含 均值/最大/最小 词，与同单位序列同统计量差 > 5%；时间单位 min/s/h 不参与）。

### 趋势与分组（trend_stats.py）
- 走势：末值相对首值 Δ%；|Δ%| ≤ 2% 判平稳，否则上升/下降。
- 拐点：相邻差分符号翻转且转向幅度 ≥ 0.5×序列SD 才报；平台期（连续 ≥3 点相邻相对变化 ≤5%）仅背景统计。
- 分组对比（v3）：分组维度 2–30 个取值（time 不作因子；wide_column 不做）。**因子只取设计维**（estimator/group/batch/channel/site/split/seed 按优先级取第一个）；单位维（sample/trace/well/replicate 等）不作组间因子，仅有单位维时只出 group_summary + note。**区组只取与因子交叉的维度**（≥1 个块同时含 ≥2 个因子水平；replicate 编号不作区组；优先设计维后单位维）；候选区组全不交叉（如 sample 嵌套在 batch 内：每个 sample 只属一个 batch）→ `blocked_by=None` + `nesting_note` + note 写明嵌套不可配对并提示补交叉区组。有区组 → 逐区组配对差、均值差、胜场、direction、丢一区组范围与是否稳定（同号）；区组数 <2 记 note 不可做丢一；某对 0 个可配对区组 → direction=无可配对区组 + note；无交叉区组 → 合并均值 + note「不能排除组内构成差异」；无区组且 ≥3 水平时组均值 z 超阈值记 `group_outliers`。

### 异常点（anomaly_detect.py）
- outlier：|z|>outlier_z（n≥2 且 sd>0），基线用中位数。
- jump：相邻 |相对变化| > jump_rel。
- saturation（v3）：最大值连续 ≥ `plateau_min_points` 次（精确相等，`max_plateau_min_points`）或读数等于常见上限常量 {100,1,255,1023,4095,65535} 且出现 ≥2 次、中位数 ≤0.9×cap（`cap_constant`）→ 标「可能饱和/截顶」。
- replicate_deviation（v3）：records 带 replicate 维时，同单元（其余维度全同）≥2 重复，某重复相对同单元均值偏离 > replicate_rel_dev。
- plateau：仅背景统计，不作为异常。
- 重复覆盖：`per_dataset[].stats.replicate_coverage` 写 cells / cells_with_replicates / cells_single，并覆盖全部序列；无 replicate 维或全 n=1 时写 note「无法评估重复变异（不可判）」。
- 维度水平数：`per_dataset[].stats.dim_levels` 记每个分组维在本序列内的不同取值数（=1 表示该维恒定，如只测 1 个 seed 时 seed=1，不作「异常点聚集」区分证据）。
- 类型排序与上报上限：outlier → jump → saturation → replicate_deviation；`--max-per-case 8` 默认，超限只截上报不改计数。

### 可能原因（cause_rank.py → cause/rank@3）
- 维度聚集 ≥2 异常点 = 强；单点 = 中（维度扩到 split/estimator/seed/group/trace/site/replicate）；序列内恒定维度（`dim_levels=1`）不计入聚集。
- 饱和/截顶：有 saturation 点 → 强（≥2 点）或中；重复内偏离 → 强（≥2 点）或中。
- 组间对照：有区组且 n_blocks≥2 且丢一稳定 = 强（仅统计差异）；方向不一致 = 中；0 可配对区组 = 中（无法配对）；无交叉区组（无区组配对或区组嵌套） = 中（合并均值，按 (因子,对,口径) 聚合成一条并注明跨序列方向是否一致）。
- 组均值离群 = 中；来源冲突 = 中（先核口径）；高偏离（≥100%）= 强（数据质量）；单位缺失 = 中。
- 无任何证据 → 「证据不足」，不脑补；排序 强→中→证据不足，同级按证据条数降序，上限 16 条，编号 C-01…

### 复核步骤、后续建议与三块（recheck_followup.py → recheck/followup@3）
- 复核四要素：动作 / 对象 / 字段 / 判读标准（+ recheck_id、checkable、priority、kind）；来源：异常点、维度元数据、饱和量程、重复记录、组间对比（含方向翻转/0 区组/无区组）、冲突、缺口、n=1 覆盖、无异常边界点；上限 24 条。
- 后续建议：改动 / 目的 / 证据缺口；按饱和、重复、n=1、方向翻转、0 区组、无区组、稳定差异复现、冲突、缺口、单位/量程、维度元数据、边界点顺序生成，去重，上限 10 条。
- `plan`：objective / hypothesis（取前 3 条原因候选，标证据强度）/ variables（independent 由异常维度与组间因子，dependent 由 trend，controlled 由 blocked_by）/ controls / steps / parameters（阈值、n、replicate_rel_dev）/ resources / readout_criteria。
- `risks`：每条 {risk, source, severity, mitigation}，来源为原因 causation_risk、饱和、重复覆盖、组间过度概括、冲突、缺口。
- `confirmations`：safety / ethics / equipment_availability / expert_confirmation 一律 `status=待人工确认` + note 说明脚本为何不能代替。

### 校验（verify_check.py → verify/check@3，12 条）
five_segments · report_len(≥200 去空白) · contract_fields · status_verdict · thresholds_declared · anomaly_traceability · conflict_two_sided · n1_declared · saturation_marked · group_basis · recheck_four_elements · gap_and_flag_sync。退出码恒 0，判据看 `validator_verdict`。

## 异常处置
| 情形 | 处置 |
|-|-|
| 坏 xlsx / 空文件 / .xls 等不支持格式 | 记 material_gap（含原因），flags 记 unreadable |
| PDF 无文本层 | 记 gap，不编造正文；缺口同步进 uncertainties.unverifiable |
| 同名测度跨来源单位/数值不一致 | `conflicts(value_across_sources / unit_across_sources)`，causes 出冲突候选 |
| 饱和平台 / 上限常量 | saturation 异常 + 饱和/截顶候选 + 量程复核项 + 风险条目 |
| 无重复维 / 全 n=1 | replicate_coverage.note 写不可判；recheck「确认 n=1 状态」；report 明示 |
| 方向随区组翻转 / 0 可配对区组 | 只报方向不一致 / 无可配对区组，不声称总体效应 |
| 因子与区组嵌套（sample 只属一个 batch）/ 仅单位维 n=1 | 不强行配对：退化合并均值并 note 写明嵌套，或只出组汇总（0 对比较） |
| 无任何异常 | 原因降级证据不足，不虚构 |
| 预算过半 | 冻结 status=partial 定稿 |

## 维护
版本 3.0.0（2026-12）。在 v2（五段 + 4 条机检 + 7 脚本）基础上：数据层扩 xlsx 多 sheet / 宽表拆列 / `.m` / PDF / 单位 / 冲突，分析层加分组配对与丢一敏感性、饱和与重复判定，交付层加 plan/risks/confirmations 三块与 12 条机检，并增两臂机制消融对照（examples/ablate_compare.py）。

# result.json 结构与机检项（research-data-cleaner）

> 本文件说明 scripts/ 五步流水线写出的产物结构。所有示例数字均为合成夹具跑出的示意值，不是正式答案。

## 1. /app/output/result.json 顶层

| 键 | 来源脚本 | 说明 |
|---|---|---|
| `case_id` | intake | 取自 `/input/case.json` 的 `case_id/caseId/case/id`，否则用输入目录名 |
| `status` | intake 初值 → verify 定稿 | `complete`（11 项机检全过）/ `partial`（有检查失败）/ `failed`（case.json 不可读） |
| `result.inputs` | intake | 文件清单（path/sha256/size/role/encoding/faults/note）、表清单（table_id/source/n_rows/n_cols/columns/parse_warnings）、parse_notes |
| `result.rules` | rules | 逐表逐列的 type、source_unit、target_unit、unit_basis、bounds、key_columns、key_source 与 gaps |
| `result.cleaning` | clean | 逐表摘要、imputation（恒 `performed:false`）、rows_deleted_total（恒 0）、duplicate_policy、outputs |
| `result.quality_report` | report | 质量报告 JSON 全量（同 `quality_report.json`） |
| `result.report` | report | 质量报告 Markdown 全文 |
| `result.verification` | verify | `verdict`、`failed_checks`、11 项 `checks[]`（id/passed/detail[/count]） |
| `result.limits` | verify | PASS 时为空列表；否则写明失败检查项 |
| `claims[]` | report | 每条含 `claim_id`、`text`、`locator`（回指 quality_report.json 字段）、`evidence`、`status:"computed_from_cleaned"` |
| `uncertainties[]` | intake/report | 每条含 `id`、`topic`、`detail`、`action`、`where` |
| `changelog[]` | 全部 | 每条 `{at, stage, msg}` |
| `sources[]` | intake | 输入文件 `{path, sha256, size, role}` |
| `artifacts[]` | 全部 | 产出文件绝对路径 |

## 2. /app/output 其它产物

| 文件 | 说明 |
|---|---|
| `raw_snapshot.json` | 解析出的原始表逐字快照（表头 + 原始单元格），供复核与回滚对照 |
| `cleaned_t<NN>.csv` | 每表一份清洗后 CSV：`__row_id__` + 各列 + `__flags__`（含 `col:qc=out_of_range`、`col:missing=<class>`、`duplicate_of=Rxxxx` 等） |
| `cleaned.csv` | 仅当输入恰有 1 张表时额外写出 |
| `change_ledger.jsonl` | 逐格变更台账：`change_id, row_id, field, kind, original, new, rule_id, detail[, trace]`；`trace={from_unit,to_unit,factor,offset,orig_values,new_values}` |
| `quality_report.json` / `quality_report.md` | 只从 `/app/work/cleaned.json` 重算出的质量报告 |
| `verify.json` | `verdict`、`failed_checks`、`checks[]`、`at` |

工作区 `/app/work/` 另存 `intake.json`、`texts.json`、`rules.json`、`cleaned.json` 供步骤间传递与复核。

## 3. 规则号（rule_id）

| rule_id | 含义 |
|---|---|
| `R-missing-blank` | 空白（含零宽/不换行空格清理后为空）→ `missing_class=blank` |
| `R-missing-text` | 文本缺失标记（NA/N/A/NaN/null/-/?/missing 等）→ `coded_missing`，text=`NA` |
| `R-missing-sentinel` | 编码哨兵（`-999/-9999` 或 `--extra` 追加）→ `coded_missing`，保留 `orig_value` |
| `R-missing-nd` | 未检出（ND/未检出/not detected）→ `not_detected`，text=`ND` |
| `R-censored` | 删失值 `<x`、`≤x`、`>x`：保留前缀；可换算时同步换算并写 trace；`<`/`≤` 记 `missing_class=below_detection` |
| `R-unit-convert` | 单位换算（Decimal；`trace` 可复算 `orig*factor+offset=new`） |
| `R-number-format` | 数值格式归一（去千分位逗号、全角/Unicode 负号、`×10^`、去空白、`±` 统计对、`1.2-3.4` 范围） |
| `R-date` | 日期归一为 `YYYY-MM-DD`（仅 `YYYY-M-D`、`YYYY/M/D`、`YYYY.M.D`、`YYYY年M月D日` 形态） |
| `R-text` | 文本列去空白/零宽；日期列无法解析时打 `date_unparsed` |

## 4. 变更 kind

`unit_convert`、`number_format`、`date_normalized`、`missing_marker`、`censored_normalized`、`text_norm`、`whitespace`。**不会出现任何 impute/fill 类 kind**（V04 机检）。

## 5. 机检 11 项（verify.py）

| id | 检查内容 |
|---|---|
| `V01_contract_fields` | `case_id` 与 output_contract 要求的全部字段存在且非 null |
| `V02_status_final` | 定稿 status ∈ {complete, partial, failed} |
| `V03_row_conservation` | 每表 rows_out == rows_in，且与 cleaning 摘要一致 |
| `V04_no_imputation` | `imputation.performed is False`；缺失格无 value、无 `zero_value`、text 仅限 `""/"NA"/"ND"/"<…"/"≤…"`；无 impute/fill 变更 |
| `V05_ledger_integrity` | 台账每条与 changed 格 1:1；change_id 唯一；7 个必备键齐全；`original==raw`、`new==text`；每格恰 1 条 changes |
| `V06_convert_recompute` | 每条 trace 独立复算 `orig*factor+offset==new`（容差 `max(1e-6, |new|*1e-6)`）并与格值一致 |
| `V07_qc_flag_consistency` | 越界格数 == `qc_violation_count` == `qc_violations` 列表长度 == `quality_report.totals.out_of_range` |
| `V08_report_consistency` | 报告 totals 与逐表逐字段数字 == 从 cleaned.json 独立重算 |
| `V09_missing_class_valid` | missing_class ∈ {blank, coded_missing, not_detected, below_detection, None}；原始值 `"0"/"0.0"/"0.00"` 必须是 0 且不得归为缺失 |
| `V10_sources_and_snapshot` | sources 覆盖全部输入文件；盘上 sha256 复算一致；raw_snapshot 表数 == intake 表数 |
| `V11_data_present` | 至少 1 张表且 ≥1 行 |

# 结果结构与机检口径（result-schema）

本文件说明 `result.json` 的稳定结构、方法选择规则、清洗规则编号与 13 项机检，便于人工复核与二次开发。

## 1. 顶层结构

```json
{
  "case_id": "…",
  "status": "complete | partial | failed",
  "result": {
    "inputs": {}, "analysis_plan": {}, "qc": {}, "cleaning_rules": [],
    "cleaned_files": [], "descriptives": {}, "analyses": [],
    "multiple_comparisons": {}, "crosscheck": {}, "queries": {},
    "figures": [], "chart_choices": [], "interpretation": {},
    "code": {}, "environment": {}, "report": "", "verification": {},
    "contract_fill": {}, "status_note": null, "partial_reasons": []
  },
  "claims": [], "uncertainties": [], "changelog": [],
  "sources": [], "artifacts": [],
  "<output_contract 字段…>": "..."
}
```

- `output_contract` 的字段会出现在顶层；`report.py` 只在字段为空时填充并在 `result.contract_fill` 记录（`fields/already_present/filled_by_report/spec_notes`），不会覆盖已有值。
- `sources[]` 每个输入文件带 `path/sha256/size/role/readable`；`artifacts[]` 列出所有产物绝对路径。
- `changelog[]` 按阶段追加 `{at, stage, msg}`。

## 2. 单条分析（`result.analyses[]`）

| 键 | 内容 |
|---|---|
| `id/type/question/plan_origin/plan_reason/alpha/table_id` | 计划信息（`plan_origin` = `explicit` 或 `auto`） |
| `status` | `complete` / `insufficient_data` / `error` |
| `variables` | 涉及列与单位（如 `group/value/value_unit`、`pair`、`x/y`、`target/predictors`、`row_var/col_var`） |
| `data_scope` | 总行数、实际使用行数、分组/配对计数、缺失剔除数 |
| `descriptives` | 各组 n/mean/sd/median/q1/q3/iqr/min/max/ci_mean/skewness，或配对差值统计 |
| `assumptions` | 正态性（scipy Shapiro-Wilk 若可用，否则 D'Agostino-Pearson K²，附 Jarque-Bera）、方差齐性（Brown-Forsythe Levene 主判据 + 经典 Levene + Bartlett）；回归为残差正态性；卡方为期望频数检查 |
| `method_selection` | `chosen`、`reasons`、`alternatives_rejected[{method,why}]`、`rule_table` |
| `test` | 统计量、df、p、`p_raw` 之外的可读字段、`significant_at_alpha`、CI；OLS 含 `coefficients[]`、`r_squared`、`adj_r_squared`、`f_statistic/f_df1/f_df2/f_p`、`residual_sd` |
| `effect_size` | `primary{name,value,ci,direction,note}` + `secondary`（如 Cliff's δ、Cohens d、ω²） |
| `posthoc` | 仅 ≥3 组总体显著时：Holm 校正成对比较 |
| `sensitivity` | 去重后 / 剔除异常值后按同一检验族重算的 `{ok,method,statistic,p,significant,n_removed,same_conclusion}` |
| `ci_significance_consistency` | CI 是否与检验结论一致 |
| `interpretation` | `{text, headline, caveats, ok}` |

## 3. 方法选择规则（`method_selection.rule_table`）

| 情形 | 2 组 | ≥3 组 |
|---|---|---|
| 各组合格正态 + 方差齐 | Student t（`student_t`） | 单因素 ANOVA + Holm 事后比较 |
| 各组合格正态 + 方差不齐 | Welch t（`welch_t`） | Welch ANOVA；失败回退 Kruskal-Wallis |
| 存在组拒绝正态 / 无法检验 | Mann-Whitney U（`mann_whitney_u`） | Kruskal-Wallis（`kruskal_wallis`） |

- 配对：差值正态 → 配对 t（`paired_t`）；否则 Wilcoxon 符号秩（`wilcoxon_signed_rank`）。
- 相关：两变量均正态 → Pearson；否则 Spearman（另一个作稳健性参考）。
- 卡方：2×2 附 Fisher 精确检验；期望频数 <5 的格子 >20% 或最小期望 <1 时置 `validity_warning` 并登记 uncertainty。
- 效应量：t → Hedges' g（+ Cohen's d、CI、量级）；MWU → rank-biserial r 与 Cliff's δ（分层 bootstrap CI）；ANOVA/Welch → η²（分层 bootstrap CI）+ ω²；KW → ε²；配对 t → d_z/g_z；相关 → r²；卡方 → Cramér's V；回归 → R² / 调整 R²。
- 显著性阈值默认 α=0.05，可由 `case.json` 的 `alpha` 或 `significance_level` 覆盖；主检验族做 Holm-Bonferroni 校正（`result.multiple_comparisons.primary_family`）。

## 4. 清洗规则编号（`result.cleaning_rules[]`，均 `destructive:false`）

| 编号 | action | 说明 |
|---|---|---|
| C01 | `strip_whitespace_and_zero_width` | 去首尾空白、NBSP/全角空格、零宽字符（仅格式） |
| C02 | `unify_minus_sign` | Unicode 负号（−/–/—/－）统一为 ASCII `-` |
| C03 | `missing_token_to_empty` | `NA/N/A/null/./-` 等缺失标记 → 空并计入缺失；A0 不误伤标识符（如 `p01`、`2023-2024`） |
| C04 | `flag_exact_duplicates` | 完全重复行保留并打标 `_exact_dup=1/_exact_dup_of`；分析按未去重 + 去重敏感性双口径 |
| C05 | `flag_outliers_iqr_mad` | IQR 1.5/3.0 围栏 ∪ 修正 z>3.5 仅打标；不删除不缩尾 |
| C06 | `no_imputation_no_row_drop` | 恒登记：缺失保持为空、不填补、不整行删除 |

## 5. 独立机检（`verify.py`，写入 `result.verification` 与 `/app/output/verify.json`）

| 编号 | 检查 |
|---|---|
| V01_contract_fields | 契约字段齐全且非 `null` |
| V02_status | `status` 与完成度一致（全完成=complete，部分完成/有 QC 表=partial，失败=failed） |
| V03_case_id | 结果与 `case.json` 的 `case_id` 一致 |
| V04_structure | 完成分析有 `test/method_selection`；未完成有 `error` |
| V05_descriptives_recompute | 从 `raw_snapshot.json` 重算组 n/mean/sd/median 与配对差值均值并比对 |
| V06_test_recompute | 用 `statlib` 从原始快照重跑检验，比对统计量与 p（相对容差 2e-4） |
| V07_ci_consistency | 均值差 CI = diff ± t_crit·se；CI 含 0 ⇔ 不显著；相关 CI 含 r |
| V08_effect_size_recompute | 由组均值/标准差/n 重算 Hedges' g、η²、rank-biserial、Cramér's V 等 |
| V09_no_imputation_no_drop | `cleaned_*.csv` 行数 = 输入行数 = qc 计数；缺失格数一致；C06 已登记 |
| V10_report_traceable | 解读文本中的统计量/p 文本与结构化字段一致 |
| V11_evidence_files | `sources` 带 sha256、figures 文件存在非空、`analysis_report.md` 与 cleaned 文件存在 |
| V12_conclusions_consistent | `significant_at_alpha ⇔ p<alpha`；`test.method == method_selection.chosen`；每个完成分析有对应 claim |
| V13_multiple_comparisons | 所有有 p 的完成分析都在 `primary_family` 且 `p_holm ≥ p` |
| V14_scipy_crosscheck（仅环境有 scipy） | 与 scipy 对拍统计量/p，输出最大偏差 |

## 6. 输出契约关键词映射

`report.py` 按字段名与契约说明中的关键词映射：`clean/清洗`、`missing/缺失`、`outlier/异常`、`duplicat/重复`、`descr/描述`、`assump/假设/正态`、`effect/效应量`、`ci/confidence/置信区间`、`method/test/检验`、`chart/图`、`sql/query/数据库`、`code/代码`、`interpret/解读`、`report/报告`、`answer/结论`、`limit/caveat/uncertain/局限`、`source/来源`、`verif/qc/质量`、`reproduc/artifact/复现产物`，以及精确名 `claims`、`uncertainties`。英文关键词按整词或前缀匹配（避免 `eta` 误命中 `interpretation`）；未识别字段回退为通用汇总并在 `note` 注明。

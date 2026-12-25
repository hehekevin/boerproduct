---
name: stat-analysis-interpreter
description: 面向结构化数据的可复核统计分析技能。读取 /input 下的数据表（CSV/TSV/TXT/XLSX/SQLite/JSON 内联表）与题目要求，完成无损清洗与质量检查、假设驱动的检验选择（正态性/方差齐性 → 参数或秩检验）、组间比较、配对检验、相关、OLS 回归、列联表卡方与只读 SQL 查询，输出描述统计、检验结果、效应量、置信区间、SVG 图表、中文解读以及 13 项独立机检结果。全程不填补缺失、不删行、不缩尾、不静默修改异常值，所有数字由脚本实时计算并可复算。
---

# 统计分析与结果解读（stat-analysis-interpreter）

## 何时使用

运行期输入为 `/input/case.json`（含 `case_id`、`analysis_request`/`task`、`alpha`、`output_contract`，可能有内联表、数据字典、`sql` 查询），
同目录可能有 `task.md`、数据表（`.csv/.tsv/.txt/.xlsx/.sqlite/.db/.json`）与字典/规则文件。
任务是对数据做**清洗 + 统计 + 解读**，交付「结果 + 质量与复现证据 + 不确定说明」。

## 六条硬纪律

1. **保留原始值**：清洗只做格式规范化与标记；缺失不填补、不删行、不缩尾、不静默替换；异常值只打标并在敏感性分析里给「剔除后」口径。
2. **假设决定方法**：先检验正态性（各组合格才考虑参数检验）与方差齐性（Brown-Forsythe Levene 为主判据），再按规则选 Student t / Welch t / ANOVA / Welch ANOVA / Mann-Whitney U / Kruskal-Wallis / 配对 t / Wilcoxon；不凭感觉指定检验。
3. **报告完整**：每个检验同时给统计量、p 值、效应量、区间估计与样本量；多重比较用 Holm 校正；解读必须带 α、方向、效应量与边界，显著不写因果、不显著不写「证明无差异」。
4. **数字只信脚本**：所有数字由 `scripts/` 实时算出并写入 `result.json`；禁止在 SKILL 或结果里手写/预置答案数字，缺什么就登记 `uncertainties`。
5. **退出码恒 0**：单步失败不中断；结论看 `result.json` 的 `status` / `verify.json` 的 `verdict`，不看 shell 退出码。
6. **位置用校验式**：脚本定位必须检查标志文件存在，禁止裸 `find | head`。

## 运行环境

- 只有 `python3`（3.12 标准库），无第三方包、无网络、无 node；工作目录 `/app/work`，产物目录 `/app/output`；预算 64 请求 / 900 秒。
- 统计内核 `statlib.py` 为纯标准库（分布函数、分位数、D'Agostino-Pearson、t/Welch/ANOVA/KW/MWU/Wilcoxon、卡方/Fisher、Pearson/Spearman、Hedges' g、bootstrap、OLS）；若环境装了 scipy 仅用于**对拍**，不是依赖。

```bash
SK=/skills/weekly-skill/scripts
[ -f "$SK/intake.py" ] || SK="$(dirname "$(find /skills /app -maxdepth 6 -type f -name intake.py 2>/dev/null | head -1)")"
[ -f "$SK/intake.py" ] && echo "OK $SK" || echo "MISSING"
```

## 执行流程（五步，按顺序）

所有命令都在 `/app/work` 下执行；每步成功与否都继续下一步，最后必看 `verify.json`。

### Step 0 取证与建骨架 `intake.py`

```bash
python3 "$SK/intake.py" --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work --out-dir /app/output
```

- 先写全契约字段骨架（`case_id/status/result/claims/uncertainties/changelog` + `output_contract` 全部字段），再解析数据。
- 扫描 `/input` 全部文件记录 sha256、编码、角色；解析 CSV/TSV（分隔符 `, \t ; |`）、纯标准库 `.xlsx`、SQLite 只读表（写 `db_schema.json`、`queries.sql`）、`case.json` 内联表（自动跳过 `analysis_request/output_contract/data_dictionary` 等元数据键）。
- 产出 `/app/work/{intake,parsed,texts}.json` 与 `/app/output/raw_snapshot.json`；看 `intake.json` 的 `tables[].columns/n_rows/parse_warnings` 确认没有漏表。漏表时用 `--extra-table <路径>` 重跑 Step 0。

### Step 1 无损清洗与 QC `qc.py`

```bash
python3 "$SK/qc.py" --case /input/case.json --work-dir /app/work \
  --out-dir /app/output --result /app/output/result.json
```

- 规范化：去首尾空白/零宽、统一负号、缺失标记（`NA/N/A/null/./-` 等）转空、千分位/下划线数字识别；逐列判类型（numeric/categorical/id/text）与单位（表头括号或数据字典）。
- 标记但不改动：精确重复行（`_exact_dup`/`_exact_dup_of`）、键重复、异常值（IQR 1.5/3.0 围栏 ∪ 修正 z>3.5）、SQLite 字段声明类型与内容不一致。
- 写 `cleaned_<tid>.csv`（原列 + `_row_id/_exact_dup/_exact_dup_of/_outlier_cols/_missing_cols`）与 `result.cleaning_rules`（C01–C06，全部 `destructive:false`，C06 恒登记）。
- 看 `qc` 摘要：若某列应为数值却被判 text（千分位/单位混写等），检查 `column_profiles` 的 `numeric_parse_rate`，必要时修输入解析而不是硬改数。

### Step 2 假设驱动的统计分析 `analyze.py`

```bash
python3 "$SK/analyze.py" --case /input/case.json --input-root /input --work-dir /app/work \
  --out-dir /app/output --result /app/output/result.json
```

- 先读显式请求：`case.json` 的 `analysis_request/analysis_plan/requests/questions/tasks/analyses/...`；没有则按题面关键词 + 数据形态自动计划（配对 → 组间 → 相关 → 回归 → 卡方，最多 8 条）。
- 支持类型：`group_comparison`（2 组 t/Welch/MWU，≥3 组 ANOVA/Welch/Kruskal + 显著后 Holm 事后比较）、`paired_comparison`（配对 t / Wilcoxon）、`correlation`（Pearson / Spearman）、`regression`（OLS，类别预测子转哑变量，指数型因变量需自行变换后说明）、`categorical_association`（卡方 + 2×2 Fisher，期望频数过小告警）、`descriptive`。
- 所有检验输出：`descriptives`、`assumptions`（正态性/方差）、`method_selection{chosen,reasons,alternatives_rejected}`、`test`、`effect_size`（Hedges' g / rank-biserial + Cliff's δ / η²+ω² / ε² / d_z / r² / Cramér's V）、`posthoc`、`sensitivity{deduplicated_rows,outliers_excluded}`、`ci_significance_consistency`。
- 若 `case.json` 或文本（`.md/.txt/.sql`）含 `SELECT/WITH` 查询：只读打开首个 SQLite（URI `mode=ro`），拒绝含写关键字的语句；结果写入 `result.queries`、`query_results.json` 与派生表 `t_sqlNN`。需要额外分析时可在 `analysis_request` 中指定 `group/value/vars/target/predictors`。
- 结果写 `result.analysis_plan / analyses / descriptives / multiple_comparisons / crosscheck / queries`。

### Step 3 解读、图表与契约字段 `report.py`

```bash
python3 "$SK/report.py" --case /input/case.json --work-dir /app/work \
  --out-dir /app/output --result /app/output/result.json
```

- 逐条生成中文解读（问题 → 数据范围 → 假设检查 → 方法选择理由 → 结果与效应量 → 结论 → 敏感性 → 注意边界），数字全部来自 `analyses`；写 `result.interpretation{summary,headlines,by_analysis,limitations,boundaries,next_steps}`。
- 选图并生成 SVG（纯字符串）：组间 = 抖动散点 + 均值 + 95% CI；配对 = 配对斜率 + 均值 ±CI；相关 = 散点 + OLS 线；回归 = 残差-拟合；卡方 = 分组柱 + 图例。写入 `/app/output/figures/` 并在 `result.chart_choices` 写明选图与「未选图」理由。
- 写 `/app/output/analysis_report.md`；生成 `claims`（每条带 `claim/statement/evidence{method,statistic,p,effect_size,ci}/strength/status`）并补齐 `uncertainties`。
- 按 `output_contract` 字段名与说明做关键词映射，填充 result.json 顶层全部契约字段（填充情况见 `result.contract_fill`）；未识别字段回退为通用汇总并注明。**不要手工改写脚本产出**——手工改动会被 Step 4 复算检查抓到。

### Step 4 独立机检与定稿 `verify.py`

```bash
python3 "$SK/verify.py" --result /app/output/result.json --case /input/case.json \
  --input-root /input --work-dir /app/work --out-dir /app/output
```

- 13 项独立重算：V01 契约字段齐全；V02 status 与完成度；V03 case_id；V04 结构完整；V05 描述统计复算；V06 从 `raw_snapshot` 重跑检验比对统计量/p；V07 CI 与显著性一致；V08 效应量复算；V09 不填补不删行（行数/缺失数守恒）；V10 报告数字可溯源；V11 证据文件（sources sha256、figures、report、cleaned 存在）；V12 显著性标志与 claims 一致；V13 多重比较完整；有 scipy 时额外对拍（V14）。
- 写 `result.verification{verdict,checks,n_passed,n_checks}` 与 `/app/output/verify.json`。`verdict=FAIL` 时如实保留失败项并登记 `U-verify-fail`，不要伪造通过。

## 收尾自检（交付前逐条过）

1. `/app/output/result.json` 可解析，含 `case_id/status/result/claims/uncertainties/changelog` 与契约全部字段且非 `null`。
2. `/app/output/verify.json` 的 `verdict` 为 `PASS`；若 `FAIL`/`partial`，`uncertainties` 有因有果，`status` 如实。
3. 每个完成分析都有 `test`、`method_selection`、`effect_size`、`interpretation`；每条 `claims[]` 都有 `evidence`。
4. `result.cleaning_rules` 含 `no_imputation_no_row_drop`；`cleaned_*.csv` 行数 = 输入行数。
5. 图表在 `result.figures` 列出且文件存在；`chart_choices` 有选图理由与未选图说明。
6. 材料缺失/无法判断/运行失败分别写入 `uncertainties`，不编造数字或结论。

## 失败与降级

- 所有脚本入口 `run_safe`：异常/参数错误一律捕获并 exit 0，已落盘的骨架与产物保留。
- `case.json` 不可读：`case_id` 回退目录名，`status=failed`，登记 `U-intake-main`，继续解析数据文件。
- 无数据表：`analyze` 写 `U-analyze-notables`，`status=partial`，仍输出完整报告与机检。
- 样本量不足/组内常量/自由度不足：该分析 `status=insufficient_data` 或 `error`，其余分析照常进行，`uncertainties` 写 `U-<AID>-incomplete`。
- 非正态或无法检验正态：自动改用秩检验并在 `method_selection` 说明，同时登记 `U-<AID>-normality`。

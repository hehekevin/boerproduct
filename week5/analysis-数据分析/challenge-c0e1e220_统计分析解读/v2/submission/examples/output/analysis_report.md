# 统计分析与结果解读报告（demo-stat-001）

> 生成时间：2026-12-25T13:50:44；显著性水平 α = 0.05；所有数字由本包脚本实时计算，未预置答案。

## 0. 摘要

数据：1 张表，共 61 行；缺失单元格 5 个（不填补、不删行），精确重复行 1，异常值打标 4 个（不删除）。 共计划并执行 4 条统计检验（完成 4，未完成 0），α=0.05。 方法：A01（Mann-Whitney U 检验）；A02（Wilcoxon 符号秩检验）；A03（Spearman 秩相关）；A04（普通最小二乘回归）。 达到统计学显著的有：A01：干预后收缩压两组是否有差异（p < 0.001）。 未达显著的有：A02、A03。 所有结论均附效应量与置信区间；统计显著不等于实际意义，观察性数据不作因果推断。

## 1. 数据与质量检查（QC）

### 表 t01（bp_study.csv）

- 规模：61 行 × 6 列；类型：patient_id=text，group=categorical，age=numeric，sbp_before (mmHg)=numeric，sbp_after (mmHg)=numeric，cholesterol (mmol/L)=numeric
- 单位（来自表头/数据字典）：sbp_before (mmHg)=mmHg，sbp_after (mmHg)=mmHg，cholesterol (mmol/L)=mmol/L
- 缺失：共 5 个单元格（完整行 56 / 61）；逐列：cholesterol (mmol/L)=3(4.9%)，sbp_before (mmHg)=1(1.6%)，sbp_after (mmHg)=1(1.6%)
- 重复：完全重复行 1；键（无）重复 0
- 异常值打标（不删除）：age：IQR 1.5倍=0，极端3.0倍=0，修正z>3.5=0，sbp_before (mmHg)：IQR 1.5倍=1，极端3.0倍=0，修正z>3.5=1，sbp_after (mmHg)：IQR 1.5倍=1，极端3.0倍=1，修正z>3.5=1，cholesterol (mmol/L)：IQR 1.5倍=2，极端3.0倍=0，修正z>3.5=0

清洗规则（无损、可追溯；不做填补/删行/缩尾）：

- [C02] unify_minus_sign —— Unicode 负号（−/–/—/－）统一为 ASCII '-'（影响 4，范围 t01:columns_checked）
- [C03] missing_token_to_empty —— 缺失标记（NA/N/A/null/./- 等）→ 空，纳入缺失计数；不填补（影响 3，范围 t01）
- [C04] flag_exact_duplicates —— 完全重复行：保留全部行，_exact_dup=1 并记 duplicate_of；分析按'未去重'与'去重'双口径（影响 1，范围 t01）
- [C05] flag_outliers_iqr_mad —— 异常值仅打标（IQR 1.5 倍围栏 ∪ 修正 z>3.5），不删除不缩尾（影响 4，范围 t01）
- [C06] no_imputation_no_row_drop —— 缺失 5 个单元格保持不变（空），不填补、不整行删除（影响 5，范围 t01）

## 2. 方法：假设检查与检验选择

| 分析 | 问题 | 检验方法 | 选择理由 | 统计量 | p | 显著(α) |
|---|---|---|---|---|---|---|
| A01 | 干预后收缩压两组是否有差异 | Mann-Whitney U 检验（Wilcoxon 秩和） | k=2；存在组拒绝正态（p<alpha）；方差齐性=是 | 801.5 | 1.995e-07 | True |
| A02 | 干预前后收缩压是否变化（配对） | Wilcoxon 符号秩检验 | 配对结构：同一行两列相减；差值正态性判定 → wilcoxon_signed_rank | 768.5 | 0.3813 | False |
| A03 | 年龄与基线收缩压的相关性 | Spearman 秩相关 | 至少一变量正态性被拒绝或无法检验 → Spearman 秩相关 | -0.1481 | 0.2589 | False |
| A04 | 基线收缩压与分组对干预后收缩压的OLS回归 | 普通最小二乘回归（OLS） | 连续型因变量 + 线性设定（OLS） | NA | NA | None |

## 3. 逐条结果与解读

### A01 干预后收缩压两组是否有差异

- 类型：group_comparison；状态：complete；数据范围：{"table_id": "t01", "n_total_rows": 61, "n_used": 60, "n_groups": 2, "groups_used": ["control", "treatment"], "groups_dropped_n_lt_2": [], "missing_excluded": {"group_empty": 0, "value_missing": 1}, "note": "仅剔除本分析两列中任一缺失的行；其余列缺失不影响"}
- 解读：问题：干预后收缩压两组是否有差异。 分组描述（sbp_after (mmHg)（单位：mmHg））：control 组 n=31，均值 165.5，SD 19.33，中位数 163.7；treatment 组 n=29，均值 141.3，SD 13.86，中位数 142.1。 假设检查：正态性 [control: dagostino_pearson=31.54, p < 0.001（精确值 1.42e-07）；treatment: dagostino_pearson=1.821, p = 0.4022]（判定：存在组拒绝正态（p<alpha））；方差齐性（Brown-Forsythe Levene）F=0.001539, p = 0.9688 → 方差齐。 方法选择：Mann-Whitney U 检验（Wilcoxon 秩和）。理由：k=2；存在组拒绝正态（p<alpha）；方差齐性=是。 Mann-Whitney U 检验 结果：U = 801.5（U_control = 801.5，U_treatment = 97.5），z = 5.2，p < 0.001（精确值 2.00e-07）（p 口径：normal_approx_with_continuity_and_tie_correction）；中位数差（control − treatment）= 21.6（单位：mmHg）。 效应量：rank-biserial r = 0.7831（|r|≥0.3 小, ≥0.5 中, ≥0.7 大（Cohen 1988 对 r 的惯例）；bootstrap 95% CI [0.6083, 0.9221]），Cliff's δ = 0.7831，bootstrap 95% CI [0.6083, 0.9221]。 结论（α=0.05）：在该显著性水平下，不同 group 组的 sbp_after (mmHg) 差异有统计学意义。 敏感性分析：剔除精确重复行后重算（n 减少 1 行）statistic=773.5，p < 0.001（精确值 2.98e-07） → 结论与主分析一致。 敏感性分析：剔除异常值后重算（n 减少 1 行）statistic=772.5，p < 0.001（精确值 3.23e-07） → 结论与主分析一致。
- 注意：统计显著不等于实际重要：需结合效应量 0.7831 与专业意义判断。
- 注意：置信区间是均值差/参数的区间估计，不是个体观测值的取值范围（个体范围约 ±1.96·SD）。
- 注意：观察性数据只能说明关联，不能表述为因果（除非设计为随机对照试验）。
- 注意：样本量较小时检验效能低，非显著结果不能解读为'没有差异'。
- 敏感性：{"deduplicated_rows": {"ok": true, "method": "mann_whitney_u", "statistic": 773.5, "p": 2.97826e-07, "significant": true, "n_removed": 1, "same_conclusion": true}, "outliers_excluded": {"ok": true, "method": "mann_whitney_u", "statistic": 772.5, "p": 3.22619e-07, "significant": true, "n_removed": 1, "same_conclusion": true}}

### A02 干预前后收缩压是否变化（配对）

- 类型：paired_comparison；状态：complete；数据范围：{"table_id": "t01", "n_total_rows": 61, "n_pairs_used": 59, "missing_excluded": {"a_missing": 1, "b_missing": 1, "either_missing": 2}}
- 解读：问题：干预前后收缩压是否变化（配对）。 配对样本 n=59（剔除任一缺失 2 行）；差值（sbp_before (mmHg) − sbp_after (mmHg)）均值 -2.073，SD 17.4，中位数 -3.1。假设检查：差值正态性 dagostino_pearson=43.43，p < 0.001（精确值 3.71e-10）。 方法选择：Wilcoxon 符号秩检验（配对结构：同一行两列相减；差值正态性判定 → wilcoxon_signed_rank）。 结果：W = 768.5（W+ = 768.5，W− = 1002），p = 0.3813（p 口径：normal_approx_with_continuity_and_tie_correction）；差值中位数 -3.1；符号秩效应量 r = -0.1316。 附：均值差的 t 区间 95% CI [-6.608, 2.462]（bootstrap 95% CI [-7.129, 1.665]），即使主检验为非参数也给出位置差区间便于解释。 结论（α=0.05）：配对差值无统计学意义，不能断言前后无变化。
- 注意：配对检验要求同一对象的两次测量一一对应；若配对关系错位，结果无效（已按行对齐）。
- 注意：统计显著不等于实际重要，请结合 d_z 与最小临床/实际意义差判断。
- 注意：差值分布若严重偏态，Wilcoxon 检验更合适（已按正态性自动选择）。
- 敏感性：{"deduplicated_rows": {"ok": true, "method": "wilcoxon_signed_rank", "n_nonzero": 58, "n_zero_dropped": 0, "w_plus": 750.5, "w_minus": 960.5, "statistic": 750.5, "z": -0.809081, "p": 0.418468, "p_method": "normal_approx_with_continuity_and_tie_correction", "alpha": 0.05, "significant_at_alpha": false, "median_diff": -2.5, "same_conclusion": true}}

### A03 年龄与基线收缩压的相关性

- 类型：correlation；状态：complete；数据范围：{"table_id": "t01", "n_total_rows": 61, "n_used": 60, "missing_excluded": 1}
- 解读：问题：年龄与基线收缩压的相关性。 有效样本 n=60（成对完整；剔除缺失 1 行）。假设检查：age 正态性 p = 0.4703，sbp_before (mmHg) 正态性 p = 0.0183。 方法选择：Spearman 秩相关（至少一变量正态性被拒绝或无法检验 → Spearman 秩相关）。 结果：Spearman ρ r = -0.1481，95% CI [-0.3874, 0.11]，p = 0.2589；r² = 0.02192（解释 2.192% 的方差）。 稳健性参考：Pearson r = -0.0653，p = 0.6201。 结论（α=0.05）：未发现 age 与 sbp_before (mmHg) 有统计学显著相关（区间 95% CI [-0.3874, 0.11]），不能断定无关联。
- 注意：相关 ≠ 因果：横断面数据无法确定方向性，也不能排除混杂。
- 注意：Pearson r 只度量线性关联；非线性关系请结合散点图（figures）与 Spearman ρ 判断。
- 注意：CI 为 Fisher z 区间；n 较小时区间很宽。
- 敏感性：{"deduplicated_rows": {"ok": true, "method": "spearman", "n": 59, "statistic": -0.147498, "r": -0.147498, "r_squared": 0.0217557, "p": 0.264926, "alpha": 0.05, "significant_at_alpha": false, "ci": {"low": -0.388891, "high": 0.112847}, "ci_method": "fisher_z", "df": 57, "rho": -0.147498, "note": "p/CI 由秩的 Pearson 近似（t 分布 df=n-2；CI 为 Fisher z）", "same_conclusion": true}}

### A04 基线收缩压与分组对干预后收缩压的OLS回归

- 类型：regression；状态：complete；数据范围：{"table_id": "t01", "n_total_rows": 61, "n_used": 59, "missing_excluded": 2, "listwise_deletion": true, "note": "OLS 采用成对完整行（listwise）；剔除数已记录"}
- 解读：问题：基线收缩压与分组对干预后收缩压的OLS回归。 OLS 回归：n=59（成对完整；剔除缺失 2 行），因变量 sbp_after (mmHg)，预测变量 sbp_before (mmHg)、group。 模型：R² = 0.636，调整 R² = 0.623，F(2, 56) = 48.92，p < 0.001（精确值 5.14e-13）；残差 SD = 12.68。 系数（以自变量每变化 1 个单位为尺度）：intercept：β = 4.541（95% CI [-43.16, 52.24]，p = 0.8494）；sbp_before (mmHg)：β = 1.059（95% CI [0.7467, 1.371]，p < 0.001（精确值 7.61e-09）），显著；group=treatment：β = -24.1（95% CI [-30.73, -17.48]，p < 0.001（精确值 1.15e-09）），显著。 残差正态性：dagostino_pearson=80.08，p < 0.001（精确值 0.00e+00）（拒绝正态 → 系数 p/CI 只能作近似，可考虑稳健标准误或变量变换；见限制说明）。 结论（α=0.05）：模型整体有统计学意义（F = 48.92，p < 0.001（精确值 5.14e-13）），sbp_after (mmHg) 的线性解释比例为 63.6%。
- 注意：线性设定是给定的：若关系呈曲线，R² 与系数会误导（看残差图）。
- 注意：未正式检验同方差性：若残差随拟合值扩散，p 值与 CI 不可靠。
- 注意：观察性数据中回归系数是条件平均关联，不是因果效应；预测变量间相关（共线性）会使系数不稳定。
- 注意：R² 低不代表无关系，高点亦不代表因果。

## 4. 多重比较

- A01：原始 p=1.995e-07，Holm 校正 p=5.986e-07（校正后显著）
- A02：原始 p=0.3813，Holm 校正 p=0.5178（校正后不显著）
- A03：原始 p=0.2589，Holm 校正 p=0.5178（校正后不显著）

## 5. 图表（decision：为什么画这种图）

- A01：选择 `dot+mean_ci`——组间比较：点图显示全部分布，横线与误差线显示均值及 95% CI，避免只画柱状图掩盖分布；未选：只画柱状图（掩盖分布与样本量）、饼图（连续变量不适用）
- A02：选择 `paired_slope+mean_ci`——配对设计：同一行两点的连线呈���个体变化方向，加粗点为均值与 95% CI；未选：两独立柱（忽视配对结构）
- A03：选择 `scatter+ols_line`——两连续变量：散点图 + OLS 参考线，可同时看线性趋势、非线性与离群点；未选：折线连接散点（x 非有序时间变量时错误暗示趋势）
- A04：选择 `residual_vs_fitted`——回归诊断：残差-拟合图用于检查线性/同方差；点在 0 线两侧随机分布才支持线性设定；未选：只给 R² 不给残差图（无法发现非线性/异方差）

- 图：`figures/A01_sbp_after (mmHg)_by_group.svg`（dot+mean_ci）
- 图：`figures/A02_paired_slope.svg`（paired_slope+mean_ci）
- 图：`figures/A03_scatter_sbp_before (mmHg)_vs_age.svg`（scatter+ols_line）
- 图：`figures/A04_residual_vs_fitted.svg`（residual_vs_fitted）

## 6. 解释、限制与适用边界

- 限制：统计显著不等于实际重要：需结合效应量 0.7831 与专业意义判断。
- 限制：置信区间是均值差/参数的区间估计，不是个体观测值的取值范围（个体范围约 ±1.96·SD）。
- 限制：观察性数据只能说明关联，不能表述为因果（除非设计为随机对照试验）。
- 限制：样本量较小时检验效能低，非显著结果不能解读为'没有差异'。
- 限制：配对检验要求同一对象的两次测量一一对应；若配对关系错位，结果无效（已按行对齐）。
- 限制：统计显著不等于实际重要，请结合 d_z 与最小临床/实际意义差判断。
- 限制：差值分布若严重偏态，Wilcoxon 检验更合适（已按正态性自动选择）。
- 限制：相关 ≠ 因果：横断面数据无法确定方向性，也不能排除混杂。
- 限制：Pearson r 只度量线性关联；非线性关系请结合散点图（figures）与 Spearman ρ 判断。
- 限制：CI 为 Fisher z 区间；n 较小时区间很宽。
- 限制：线性设定是给定的：若关系呈曲线，R² 与系数会误导（看残差图）。
- 限制：未正式检验同方差性：若残差随拟合值扩散，p 值与 CI 不可靠。
- 限制：观察性数据中回归系数是条件平均关联，不是因果效应；预测变量间相关（共线性）会使系数不稳定。
- 限制：R² 低不代表无关系，高点亦不代表因果。
- 限制：数据存在精确重复行：主分析保留全部行，已用去重敏感性分析交叉核对；若重复源于录入错误，应以去重结果为口径并说明。
- 限制：存在缺失值：未填补；各分析按所需字段成对/成组剔除并记录剔除数；若缺失非完全随机（MNAR），估计可能有偏。
- 限制：回归为 OLS 线性设定：未做正式同方差检验与共线性诊断（VIF），残差图见 figures；样本内拟合不代表外推预测力。
- 限制：多重比较：主检验族已做 Holm 校正（significant_holm）；校正后不显著而原始显著的条目应视为探索性发现。
- 限制：本报告未做功效分析（power）与样本量估算；未涉及实验设计/论文写作（超出本题范围）。
- 边界：适用：结构化表格数据（CSV/TSV/XLSX/SQLite/JSON 内联表）的描述统计、两组/多组比较、配对比较、相关、简单/多元线性回归、列联表关联。
- 边界：不适用：生存分析/删失数据、混合效应/重复测量方差分析、时间序列、因果推断（倾向评分/工具变量）、复杂抽样加权。
- 边界：前提：行=观测单位且独立（配对设计除外）；数值列的缺失已按约定标记；分组变量水平在数据中可直接识别。
- 建议下一步：如缺失比例高（>10%），建议补充缺失机制分析或敏感性分析（如多重插补——本包默认不做）。
- 建议下一步：如专业上存在重要混杂变量，建议在回归中加入协变量或做分层分析（确认变量后可重跑）。

## 7. 可复现信息

- 运行环境：{"python": "3.13.14", "platform": "win32", "scipy_available": false, "seed": 20261225, "alpha": 0.05}
- 随机种子（bootstrap）：20261225；B=600
- 输入文件 SHA-256：[{"path": "bp_study.csv", "sha256": "b15f8c03411d90637e26d1b6e35b8fbecdad0b22836f0c58043dad23e6bc0ce7"}, {"path": "case.json", "sha256": "01a835c40d8d04a2ded5618df2b92377bf7bf6642fa2c20f6bbe25e2d22e5c97"}, {"path": "task.md", "sha256": "1199641940ee6a5c43aaa1e7af3a767f29788a576511f4debc2b94ca6767f343"}]
- 产物：["/app/output\\raw_snapshot.json", "/app/output\\cleaned_t01.csv", "/app/output\\figures\\A01_sbp_after (mmHg)_by_group.svg", "/app/output\\figures\\A02_paired_slope.svg", "/app/output\\figures\\A03_scatter_sbp_before (mmHg)_vs_age.svg", "/app/output\\figures\\A04_residual_vs_fitted.svg"]
- 脚本：{"scripts": ["analyze.py", "common.py", "intake.py", "qc.py", "report.py", "statlib.py", "verify.py"], "entrypoint": "SKILL.md 中 Step0–Step4 的 python3 命令", "stdlib_only": true, "python": "3.13.14"}

## 8. 未解决问题与需人工确认


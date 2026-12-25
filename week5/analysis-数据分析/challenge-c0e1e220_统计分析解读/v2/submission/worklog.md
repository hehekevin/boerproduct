# worklog — challenge-c0e1e220 统计分析与结果解读（stat-analysis-interpreter r2）

## v2 重写（week5，2026-12-25）

- 复核题面（107 行：七类必覆盖情形、四维评分 + GitHub 5、资源上限 50 文件/500KB/2MB、预算 64 请求/900 秒）与 v1（attempt 141357，64.0 分 partial）：v1 只有通用「5 方面审稿」模板（`build_skeleton → interpret_rollup → stat_recompute → verify_check`），产出 `severity_rubric/findings/aspect_coverage/report`，没有真正对数据做任何统计计算，是失分主因。
- 决定：按 A 方案推倒重写——新 SKILL、新脚本，放在 `week5/build/challenge-c0e1e220/v2/`，v1 原样保留不动。
- 新建 `scripts/common.py`：JSON 读写、sha256、契约字段抽取（兼容 list/dict/嵌套写法）、骨架与契约字段预填、changelog、`run_safe`（所有异常与参数错误也 exit 0）。
- 新建 `scripts/statlib.py`（纯标准库统计内核）：正态/t/F/χ² 分布与分位数、D'Agostino-Pearson 与 Jarque-Bera、Brown-Forsythe/经典 Levene、Bartlett、Student t/Welch t/配对 t、Mann-Whitney U（小样本精确 DP）、Wilcoxon 符号秩（精确子集和）、单因素 ANOVA、Welch ANOVA、Kruskal-Wallis、卡方 + 2×2 Fisher、Pearson/Spearman（Fisher z CI）、Hedges' g/Cohen's d/rank-biserial/Cliff's δ/η²/ω²/ε²/d_z/Cramér's V、分层 bootstrap、OLS（高斯消元 + 矩阵求逆 + 系数 t/p/CI）；有 scipy 时仅对拍（V14）。
- 新建 `scripts/intake.py`：先落骨架再解析；编码探测与 sha256；CSV/TSV 分隔符嗅探、纯标准库 xlsx、SQLite 只读表（`sqlite_uri` 正斜杠 + 转义、写 `db_schema.json`/`queries.sql`）、`case.json` 内联表（跳过 `analysis_request/output_contract/data_dictionary` 等元数据键）；写 `raw_snapshot.json`、`intake.json`、`texts.json`。
- 新建 `scripts/qc.py`：无损清洗六规则 C01–C06（去空白/零宽、统一负号、缺失标记转空、重复行打标、异常值 IQR∪MAD 打标、C06 恒登记不填补不删行）；逐列类型/单位/缺失率/数值解析率；SQLite 字段声明类型与内容对照；输出 `cleaned_<tid>.csv`、`cleaning_rules`、`qc` 摘要与 `qc_full.json`（全量重复/离群行供敏感性分析）。
- 新建 `scripts/analyze.py`：显式请求优先（`analysis_request/analysis_plan/requests/questions/tasks/analyses/...`，支持 group/value/vars/target/predictors/pair），无则按题面关键词 + 数据形态自动计划；假设驱动的组间/配对/相关/回归/卡方/描述执行器；效应量、区间、Holm 主检验族与事后比较、去重与剔异常敏感性；SQLite 只读查询（`SELECT/WITH` 且不含写关键字，路径拼 `input-root`），结果写 `query_results.json` 并登记派生表 `t_sqlNN`。
- 新建 `scripts/report.py`：逐条中文解读（问题→范围→假设→方法理由→结果→效应量→结论→敏感性→边界）；纯字符串 SVG（组间抖动散点+均值±CI、配对斜率+均值±CI、相关散点+OLS 线、残差-拟合、卡方分组柱），`chart_choices` 写选图理由与未选图说明；`analysis_report.md`；`claims` 带证据；`uncertainties` 自动补全；按 `output_contract` 字段名/说明做关键词映射填充顶层契约字段并写 `contract_fill`。
- 新建 `scripts/verify.py`：13 项独立机检（契约齐全、状态、case_id、结构、描述统计复算、从快照重跑检验比对统计量/p、CI 一致、效应量复算、行数/缺失守恒 + C06 登记、解读数字可溯源、证据文件、显著性标志与 claims、多重比较完整；scipy 可用时 V14 对拍），写 `verify.json`（含 n_checks/n_passed）与 `result.verification`，失败追加 `U-verify-fail`。
- 重写 `SKILL.md`（111 行）：六条硬纪律（保留原始值/假设决定方法/报告完整/数字只信脚本/退出码恒 0/校验式定位）、五步命令与读产物指引、收尾自检 6 条、失败与降级。
- 新建 `resources/result-schema.md`（结构、单条分析字段、方法选择规则表、清洗规则号、13 项机检、契约关键词映射）与 `resources/extra-rules.template.json`。
- 生成合成演示夹具（61 行血压 CSV + case.json + task.md：4 条请求、缺失/重复/离群值/单位表头），实跑五步产出 `examples/output/{example-result.json,verify.json,analysis_report.md,figures/*.svg}`（标注示意非正式答案）。
- 新建 `_meta/selftest.py`：5 场景 35 条断言（临床 CSV 全链、ANOVA+卡方+SQLite 查询与写 SQL 拒绝、配对 t+Welch t、空输入/极小/坏参数降级、3000 行性能），全部通过。
- 新建 `README.md`（生态十项 + 4 条实测 exit 0 的自检命令）、`SUBMISSION.md`（好任务/好作品/好效果）与本文件；准备归档、precheck、dry-run 后交核对清单，用户确认后只提交一次。

### 自测发现并修复的真实缺陷（都在提交前）

1. `variance_block` 收到 `(label, values)` 元组列表却直接传给 `statlib.levene` → 排序比较 list 与 str 报 TypeError；改为先取 values 再传。
2. 显式请求没有读取 `pair`/`pair_vars`/`pre_post` 字段 → 配对分析 `pair_vars_required`；补字段解析。
3. `case.json` 的 `analysis_request` 被 `inline_tables` 误判为内联数据表（多出 t02 假表）→ 建立元数据键跳过清单。
4. `interpret_group` 敏感性文本格式占位符 5 个但只传 4 个参数 → A01 解读抛 TypeError、claim 写「解读生成失败」；补 `statistic` 参数并修回归结论双句号。
5. 配对 SVG 函数 `L,R,T,B = …` 中 `B` 覆盖了数据参数 `B` → `A + B` 报 list+int；底边距改名为 `BM`。
6. MWU 的 Cliff's δ 用了非分层 bootstrap（把两组混在一起重抽样，CI [−0.288, 0.289] 与点估计 0.783 矛盾）→ 改为组内分层 bootstrap，CI [0.608, 0.922]。
7. `decide_and_run_groups` 用 `var.get("ok")` 判断方差检验是否可用，但返回 dict 只在子键里有 `ok` → 永远「方差齐性未判定」；改为检查 `levene_brown_forsythe.ok`。
8. 契约字段关键词 `eta` 以子串匹配命中 `interpretation`（i-n-t-e-r-p-r-**eta**-tion），导致 interpretation 被填成 effect_sizes 列表 → 英文短词（≤3 字符）改边界匹配；随后 `test` 边界匹配又不命中复数 `statistical_tests`，改为仅 ≤3 字符强制边界、其余子串匹配。
9. 无缺失时 C06 `no_imputation_no_row_drop` 不登记 → 无缺失数据 V09 失败；改为 C06 恒登记（命中数为 0 也登记）。
10. SQLite 在 Windows 下 URI 含反斜杠、且 `analyze` 取到的是相对路径 `sales.sqlite` 而非 `/input/sales.sqlite` → 统一 `sqlite_uri`（`abspath` + 正斜杠 + 转义 `?/#/%`）并在 `run_task_sql` 用 `input_root` 拼绝对路径。
11. 回归 OLS 的 claim 用 `test.p/test.significant_at_alpha`（空）→ 改取 `f_p/f_statistic` 判定强度与证据。
12. 摘要中显著项嵌套括号（「p < 0.001（精确值…）」）→ 摘要只取主句 p 文本。
13. Wilcoxon 解读只写 `W+`，与 `test.statistic=min(W+,W−)` 不一致触发 V10 → 解读补 `W = statistic（W+ = …, W− = …）`。

### 本地实测数字

- `python3 -m py_compile scripts/*.py` 全过；`python3 scripts/statlib.py` 数值自检通过（t(10)=2.22814、t(20)=2.08596、F(2,9) p=0.0500、χ²(1)=3.84146/χ²(2)=5.99146）。
- `_meta/selftest.py`：5 场景、35 条断言全部通过，0 失败；耗时 clinical 2.17s / stats_sql 2.27s / paired_welch 1.78s / 3000 行 4.62s。
- 示例链（`examples/input`）：五步退出码全 0，`verify=13/13 PASS`，`status=complete`，4 条分析完成（MWU p=1.995e-07、Wilcoxon p=0.3813、Spearman p=0.2589、OLS F=48.92 p=5.14e-13），5 条 claims，4 张 SVG，契约 12 字段全部非空。
- 负例：空输入/无 case.json → exit 0 + `status=partial` + uncertainties；1 行极小样本 → exit 0 无计划仍 PASS；坏参数 → exit 0；`DELETE` 语句被拒 `query_rejected_not_readonly_select`。
- README 4 条自检命令在 Git Bash 实测输出 `OK-1`、`OK-2`、`OK-3 13 / 13`、`OK-4 12 fields`。
- 硬指标：`SKILL.md` 111 行（≤120）、脚本 7 个（≤8）、全部 UTF-8 文本；`pre_submit_check.py` 见 `_meta/_precheck.json`。

### 待回填

- 归档：`boerproduct/week5/analysis-数据分析/challenge-c0e1e220_统计分析解读/v2/{submission,challenge.json,trace.jsonl}`。
- 平台提交：待用户确认核对清单后以主账号 xingyao（674660）提交一次，回执 attempt 填此处于下。

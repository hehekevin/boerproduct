# SUBMISSION — stat-analysis-interpreter（challenge-c0e1e220 统计分析与结果解读）

## 好任务

本题是一道「把统计判断做成可复核流水线」的作者型 Skill 题。评测器把 Skill 装到 `/skills/weekly-skill`，用固定案例 × 多次重复 ×（基础 / Skill 两条件）跑官方 Harness：运行期只有 `/input/case.json`、`task.md` 和数据文件，预算 64 次模型请求 / 900 秒，产物必须落到 `/app/output/result.json` 且带完整 `output_contract`、来源、不确定性与变更记录。题面明确列出七类必覆盖情形——缺失值、异常值、重复记录、统计假设、图表选择、代码运行、数据库字段——并强调「文字自述不能替代实际运行证据」。

真实难点有三点：

1. **统计路径不能拍脑袋**：同一份数据里可能有非正态组、方差不齐、配对结构、类别预测子与 2×2 小期望频数；检验选错，后面所有数字与解读都错。必须把「先查假设、再选方法」写成规则并留下 `method_selection.reasons`。
2. **清洗与推断相互牵连**：缺失、重复、离群值若被随手删填，样本量与结论都会变。题面要求保留原始值、规则、结果、图表/代码、质量检查五类证据，且「不静默修改或掩盖异常」。
3. **数字要能被独立复算**：模型逐条手算并不可靠；没有纯标准库统计内核，换环境（无 pandas/scipy）就断了。

## 好作品

交付一套纯 Python 3 标准库的五步流水线（7 个脚本，`SKILL.md` 111 行），把「模型负责判断与组织、脚本负责计算与留痕」拆开：

- **统计内核 `statlib.py`（纯标准库）**：正态/t/F/χ² 分布函数与分位数（Acklam 近似 + 二分反演、不完全 Beta/正则化 Gamma）、D'Agostino-Pearson 与 Jarque-Bera、Brown-Forsythe/经典 Levene 与 Bartlett、Student t/Welch t/配对 t、Mann-Whitney U（小样本精确 DP 分布，大样本正态近似含并列与连续性校正）、Wilcoxon 符号秩（精确子集和分布）、单因素 ANOVA、Welch ANOVA、Kruskal-Wallis、卡方（含 2×2 Fisher 精确与期望频数告警）、Pearson/Spearman（Fisher z CI）、Hedges' g/Cohen's d/rank-biserial/Cliff's δ/η²/ω²/ε²/d_z/Cramér's V、分层 bootstrap、OLS（高斯消元 + 矩阵求逆）；有 scipy 时仅做对拍（V14）。
- **Step 0 `intake.py`**：先落全契约字段骨架再解析；记录每个输入 sha256 与编码；CSV/TSV 分隔符嗅探、纯标准库 `.xlsx`（zip+XML）、SQLite 只读表（`sqlite_uri` 统一正斜杠、写 `db_schema.json`/`queries.sql`）、`case.json` 内联表抽取（跳过 `analysis_request/output_contract/data_dictionary` 等元数据键）；原始快照 `raw_snapshot.json` 供后续独立复算。
- **Step 1 `qc.py`**：无损清洗六规则 C01–C06（去空白/零宽、统一负号、缺失标记转空、重复行打标、异常值 IQR∪MAD 打标、**C06 恒登记不填补不删行**）；逐列类型与单位（表头括号/数据字典）；SQLite 字段声明类型与内容对照；输出 `cleaned_<tid>.csv` 与 `cleaning_rules`，缺失/重复/异常计数写 `qc`。
- **Step 2 `analyze.py`**：显式请求（`analysis_request` 等）优先、无则按题面关键词与数据形态自动计划（上限 8 条）；每条按假设选择检验（正态+方差齐→Student t/ANOVA；正态+方差不齐→Welch；非正态或无法判定→Mann-Whitney/Kruskal；配对差值正态→配对 t 否则 Wilcoxon；两变量均正态→Pearson 否则 Spearman）；输出效应量、区间、事后 Holm、去重与剔异常敏感性、CI-显著性一致性；SQLite 只读执行 `SELECT/WITH`（拒绝写关键字，路径拼接 `input-root`），结果落 `query_results.json` 并登记派生表。
- **Step 3 `report.py`**：逐条中文解读（问题→范围→假设→方法理由→结果与效应量→结论→敏感性→边界）；纯字符串 SVG（组间抖动散点+均值±CI、配对斜率、相关散点+OLS 线、残差-拟合、卡方柱），`chart_choices` 明写选图与未选图理由；`claims` 带结构化证据；`uncertainties` 自动补全；按 `output_contract` 字段名/说明做关键词映射填充顶层契约字段（整词/前缀边界，避免 `eta` 误命中 `interpretation`），`contract_fill` 留痕。
- **Step 4 `verify.py`**：13 项独立机检（契约齐全、状态一致、case_id、结构、描述统计复算、从原始快照重跑检验比对统计量/p、CI 一致、效应量复算、行数/缺失守恒且 C06 登记、报告数字可溯源、证据文件齐全、显著性标志与 claims 一致、多重比较完整；有 scipy 时加对拍），`verdict` 如实落盘，失败追加 `U-verify-fail`。
- 配套：`README.md`（生态十项 + 4 条实测 exit 0 的自检清单）、`resources/result-schema.md`（结构、方法规则表、清洗规则号、机检明细、契约映射）、`resources/extra-rules.template.json`、`examples/`（合成演示输入与实跑产物，标注示意非正式答案）。

相对 v1（套用通用「5 方面审稿」模板：`severity_rubric/findings/aspect_coverage/report`，没有任何统计计算，attempt 141357 仅 64.0 分），v2 是新 SKILL 与新脚本的整体重写，把统计计算、图表、解读与独立复算真正接进每一步。

## 好效果

**本地已测**（合成夹具，Python 3.13，Windows，`_meta/selftest.py`）：

- 5 个场景、35 条断言全部通过：① 临床 CSV 全链（61 行，注入缺失/重复/离群值；组间 MWU、配对 Wilcoxon、Spearman、含类别预测子的 OLS，4/4 完成，13/13 PASS，5 条 claims，4 张图，契约 12 字段全部非空，重跑幂等）；② 正态三组 ANOVA（η²=0.487，Holm 事后比较 3 对）+ 2×2 卡方/Fisher + SQLite 只读 `SELECT` 成功产出 3 行区域汇总、`DELETE` 被拒；③ 配对差值正态走配对 t（t(24)=−9.296）、方差不齐走 Welch t（t(29.67)=−1.581）；④ 空输入/无 case.json/1 行极小样本/坏参数：全部 exit 0，落盘 `partial`/`failed` 与 `uncertainties`；⑤ 3000 行 × 5 列端到端 4.6 秒，`verdict=PASS`。
- 示例链（`examples/input`）：五步退出码全 0，`verify=13/13 PASS`，`status=complete`，产物即 `examples/output`。
- 统计内核自检：t/F/χ² 分位数与尾概率对表；Mann-Whitney 80 例、Wilcoxon 12 例穷举对拍一致；D'Agostino-Pearson 在正态数据上 p>0.05 比例 0.924、在均匀分布上 0.095。
- 自测中抓出并修复 13 个真实缺陷（全部在提交前）：方差检验把 `(label, values)` 元组当数值列表、显式请求 `pair` 字段未解析、`analysis_request` 被误当内联数据表、敏感性分析格式占位符少一个参数、回归结论双句号、配对图 `B` 参数被底边距覆盖、Cliff's δ 误用非分层 bootstrap（CI 跨 0 与点估计矛盾）、`var_ok` 总为未判定、契约字段 `eta` 关键词误命中 `interpretation`、无缺失时 C06 未登记导致 V09 失败、SQLite Windows URI 反斜杠与相对路径未拼 `input-root`、`test` 关键词不匹配复数 `statistical_tests`、OLS claim 的 p/强度错用空字段。

**对评分维度的落点**：

- 实际效果（40）：`result.json` 契约字段齐、每条检验有假设/方法理由/效应量/CI/解读/敏感性；13 项机检从原始快照独立复算一致。
- 使用增益（25）：同一输入 5 条命令完成「清洗 → 假设 → 检验 → 解读 → 图表 → 机检」，替代模型手算与手工画图；非统计背景用户也能从 `analysis_report.md` 直接得到带边界的结论。
- 创新（15）：纯标准库的精确分布与检验实现 + 假设驱动的 `method_selection` 可审计 + 「原始快照独立复算」机检 + 无损清洗与敏感性双口径。
- 可靠体验（10）：退出码恒 0、失败也交付、参数缺失/空输入/写 SQL/小样本全部诚实降级并登记 uncertainty；脚本定位校验式；SQLite 只读。
- 生态贡献（10）：README 生态十项 + 4 条实测自检命令、result-schema 文档、补充规则模板、可导入复用的 `statlib.py`/`qc.py`。

**诚实边界**：以上均为本地合成夹具实测数字，不代表平台白板成绩；本包未做「可关闭开关」的消融两臂对照；`examples/output` 仅示意输入形态与输出结构，不是评测正式案例或预置答案；纯标准库实现未覆盖生存分析、重复测量/混合模型、时间序列与因果推断。

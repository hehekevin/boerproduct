# exp-result-anomaly v3 — 实验结果解释与异常分析 Skill

把一份实验数据（宽表曲线 / 多 sheet 工作簿 / MATLAB `.m` / 带文本层 PDF / 论文+数据表）机械解释成**五段结论 + 三块交付**——结果趋势与分组对比、异常点（离群/跳变/饱和截顶/重复内偏离）、按证据强度排序的可能原因、四要素复核步骤、后续实验建议，外加实验方案 `plan`、依据与风险 `risks`、确认项 `confirmations`。每条结论回指文件、字段、阈值与索引，第二人可复算；**只用 Python 3 标准库**。

## 五段 + 三块（与题面输出要求一一对应）

| 段 / 块 | 脚本 | 产出（result 键） |
|-|-|-|
| 趋势 + 分组对比 | `trend_stats.py` | `trend` / `trend_thresholds` / `group_compare`（配对差、胜场、丢一敏感性） |
| 异常点 | `anomaly_detect.py` | `anomalies` / `detection`（离群、跳变、饱和、重复偏离 + 阈值口径） |
| 可能原因 | `cause_rank.py` | `causes`（强/中/证据不足 + 支持/排除/因果风险） |
| 复核步骤 | `recheck_followup.py` | `rechecks`（动作/对象/字段/标准 四要素） |
| 后续建议 | `recheck_followup.py` | `followups`（改动/目的/证据缺口） |
| 实验方案（题面「实验方案设计」） | `recheck_followup.py` | `plan{objective, hypothesis, variables, controls, steps, parameters, resources, readout_criteria}` |
| 依据与风险 | `recheck_followup.py` | `risks[]{risk, source, severity, mitigation}` + `conflicts[]` + `material_gaps[]` |
| 确认项 | `recheck_followup.py` | `confirmations{safety, ethics, equipment_availability, expert_confirmation}`（一律「待人工确认」） |

另有 `data_extract.py`（把 `/input` 实际文件统一成 `work/data.json`）、`build_skeleton.py`（第 0 步落骨架）与 `verify_check.py`（12 条机检，退出码恒 0，判据写 JSON）。共 7 个主链脚本 + 1 个不进主链的两臂对照脚本 `examples/ablate_compare.py`。

## 0. 最小自检清单（2026-12 本机实测，Windows，Python 3.13，仅标准库）

```bash
T=/tmp/skill_selftest_8354_v3; rm -rf $T; mkdir -p $T/in
# ① 落骨架 + 提取（退出码 0；示例数据内嵌在 example-case.json，故 input-root 为空目录）
python3 scripts/build_skeleton.py --case examples/example-case.json --input-root $T/in --out $T/result.json --work-dir $T
python3 scripts/data_extract.py  --case examples/example-case.json --input-root $T/in --out $T/data.json --result $T/result.json
# ② 趋势与分组 + 异常点（退出码 0）
python3 scripts/trend_stats.py    --data $T/data.json --result $T/result.json
python3 scripts/anomaly_detect.py --data $T/data.json --result $T/result.json --max-per-case 8
# ③ 原因 + 复核/方案/风险/确认项（退出码 0）
python3 scripts/cause_rank.py      --result $T/result.json
python3 scripts/recheck_followup.py --result $T/result.json
# ④ 主校验器（退出码恒 0）：对示例成品应 PASS 12/12
python3 scripts/verify_check.py --result examples/example-result.json --case examples/example-case.json --out $T/verify_ex.json
# ⑤ 两臂机制消融（同输入完整臂 vs 仅均值基线），退出码 0
python3 examples/ablate_compare.py --case examples/example-case.json --input-root $T/in --out $T/ablation.json
```

实测结果：9 条命令退出码全 0；`verify_check` 对 `examples/example-result.json` 输出 `PASS 12/12`；消融脚本打印 `完整臂 verify PASS 12/12 | 基线臂 verify FAIL 10/12`，delta 为 `anomalies_detected 3 / rechecks 3 / followups 1 / risks 2 / verify_passed +2`。完整管线另由 `_meta/selftest_v3.py`（包外，8 场景 77 条断言 0 失败）与 `_meta/regression_v2_vs_v3.py`（v2/v3 同夹具对照）实测。

## 1. 输入格式（data_extract.py → data/extract@3）

真实输入是 `/input` 挂载的实际数据文件，模型不按文件名/标签猜内容：
- **CSV/TSV/文本表**：长表（每个数值列一条 series，识别 `sample/batch/channel/well/split/estimator/seed/group/trace/site/replicate` 等维度列）与宽表（时间轴 + 多数值列 → 每列一条 series，`shape=wide_column`，>400 列截断并记 `series_truncated`）。
- **XLSX**：纯标准库 `zipfile + XML` 解析 `workbook.xml`/rels，**逐 sheet** 出表；稀疏单元格按列号落位，支持共享串与 inlineStr；宽表 sheet 自动拆列。
- **MATLAB `.m`**：矩阵逐行成序列、向量成序列、范围表达式（如 `t = 0:0.1:1`）成 `matlab_range`（`role=range`，不作异常判定）、标量赋值进 `params`、函数调用进 `calls`。
- **PDF**：纯标准库 `zlib` 解流 + `Tj/TJ` 取文，抽数字+单位 facts（如「average yield was 88.0 %」）；无文本层（扫描件/CID）登记 gap，不编造正文。
- **单位识别**：表头括号/后缀单位（`r1 (mg)`、`yield_pct`）、独立 unit 列；同列出现多个单位 → `unit="a|b"` + flag + 冲突条目。
- **冲突识别**（双列来源 + 判定）：`unit_within_series` / `unit_across_sources` / `value_across_sources` / `paper_vs_data`（论文文本统计量 vs 数据同统计量差 > 5%）。
- 读不了的文件（坏 xlsx、空 csv、.xls 等）记 `material_gaps`（含原因），不崩、不脑补；`case.json` 本体不计为数据文件。

## 2. 输出格式（/app/output/result.json）

顶层：`case_id` / `status` / `result`（业务主体）/ `uncertainties` / `changelog` / `validator_verdict` / `checks_passed` / `checks_total` / `self_check`。

`result` 下：`material_gaps` / `environment` / `contract_fields` / `dataset_ids` / `thresholds` / `trend` / `trend_thresholds` / `group_compare` / `anomalies` / `detection` / `causes` / `rechecks` / `followups` / `data_flags` / `conflicts` / `source_files` / `plan` / `risks` / `confirmations` / `report` / `run_status` / `verdict` / `verdict_basis` / `source_summary`。字段级示例见 `examples/example-result.json`（合成虚构）。

## 3. 核心设计（v3 相对 v2 的变化）

1. **提取层从「能读 csv」扩到「能读真实挂载」**：xlsx 逐 sheet、宽表逐列拆序列（197 列宽表 v2 仅 2 条 series → v3 200 条）、`.m` 矩阵/范围、PDF 文本层 facts、单位冲突与跨来源冲突。
2. **分组对比有依据、不硬凑**：因子只取设计维（`estimator/group/batch/channel/site/split/seed`）；区组只取与因子**交叉**的维（≥1 块同时含两水平）；`sample` 只属一个 `batch` 时如实写「嵌套不可配对」，只出合并均值并提示补交叉区组；只有单位维（每水平 n=1）时**只出组汇总、0 对比较**。有区组时给逐区组配对差、胜场、丢一区组范围与稳定性。
3. **异常类型补全**：`outlier`（|z|>3） / `jump`（相邻相对变化>50%） / `saturation`（最大值连续 ≥3 次或触常见上限常量） / `replicate_deviation`（同单元重复偏离 >20%） / `plateau`（仅背景统计）。记录每维水平数 `dim_levels`，**恒定维（只有一个 seed 时 seed=1）不计入原因聚集**。
4. **原因候选是可复算规则**：维度聚集（强/中）、饱和截顶、重复偏离、组间配对（丢一稳定=强；方向不一致=中）、无区组/嵌套比较按 (因子, 对, 口径) **聚合成一条**并注明跨序列方向是否一致、来源冲突、高偏离≥100%、单位缺失；无证据回落「证据不足」。
5. **复核四要素 + 方案/风险/确认项三块**：复核对象定位到字段与 object；`plan` 由假设（前 3 条原因）、变量（独立=异常维度+组间因子，因变量=趋势序列，控制=区组）、步骤（前 6 条后续建议）、参数（阈值与 n）、判读标准机械拼出；`confirmations` 四项一律「待人工确认」并写明脚本为何不能代替。
6. **门槛机检 12 条**（`verify_check.py`）：五段覆盖、报告 ≥200 字、契约字段、status/verdict 一致、阈值声明且两段口径一致、异常可回指、冲突双列来源、n=1 明示、饱和必配饱和/截顶候选、组间结论有依据、复核四要素、缺口/flag 同步。退出码恒 0，判据看 `validator_verdict`。

## 4. 判定阈值（默认口径，事前声明 `result.thresholds`，声明后禁改）

| 阈值 | 默认 | 含义 |
|------|------|------|
| outlier_z | 3.0 | \|z\|>3.0 判离群（基线用序列中位数） |
| jump_rel | 0.5 | 相邻读数相对变化 >50% 判跳变 |
| plateau_min_points | 3 | 最大/平台连续 ≥3 点 |
| plateau_tol_rel | 0.05 | 平台段内相邻相对变化 ≤5% |
| trend_flat_rel | 0.02 | 末值相对首值 \|变化\| ≤2% 判平稳 |
| replicate_rel_dev | 0.20 | 同单元重复相对偏离 >20% 判重复不一致 |

## 5. 生态十项

| 项 | 内容 |
|-|-|
| 依赖 | 仅 Python 3 标准库（`json/os/re/sys/zipfile/argparse/zlib/tempfile/...`），零 pip 包，命令一律 `python3` |
| 安装 | 无需安装：把 `submission/` 作为 skill 包挂载到 `/skills/weekly-skill` 即可；本地直接 `python3 scripts/...` 运行 |
| 输入输出 | 输入 `/input/case.json` + `/input` 实际数据文件；中间 `work/data.json`；产物 `/app/output/result.json`（字段见 §2） |
| 目标用户 | 需要复核实验数据解释（异常定位、原因候选、复核清单、补实验建议）的科研人员与数据复核人 |
| 验收 | `verify_check.py` 12 条机检 + `examples/example-result.json` 成品自检 + `examples/ablate_compare.py` 两臂对照 |
| FAQ | ①为什么没有组间比较？→ 只有单位维（每水平 n=1）；②为什么没有配对差？→ 区组与因子嵌套，见 note；③为什么 n=1 不算正常？→ 重复变异不可判；④为什么没有显著性检验？→ 仅统计描述，见「已知限制」 |
| 限制 | 不做显著性检验、不 OCR、不解旧二进制 Office、不解 .mat 二进制、不做外部检索与真实实验；阈值是保守默认非标准方法 |
| 失败处理 | 全脚本捕获异常并退出码 0；坏文件登记 gap；缺 result 先落骨架；verify FAIL 如实写 JSON 且降 `partial` |
| 复用 | `trend_stats`/`anomaly_detect` 只依赖 data.json 的 `series[].records[]`，可接入任一同构结构化数据；`verify_check` 的 12 条校验可独立用于复核他人 result |
| 版本 | 3.0.0（2026-12）；相对 v2：新增 xlsx 多 sheet/宽表/`.m`/PDF/单位/冲突提取、饱和与重复偏离、分组配对与丢一敏感性、三块交付、12 条机检、两臂消融；对应归档 `week5/experiment-实验方案/challenge-8354c69a_结果解释异常分析/v3` |

## 6. 边界（诚实声明）

- 仅做**已有数据**的机械解释与复核建议，不编造湿实验测量、原因或重复；机理归因、是否截顶、冲突口径均待领域专家确认。
- 消融对照（`examples/ablate_compare.py`）是**同输入两臂机制对照**（完整管线 vs 仅均值基线），不是平台白板对照；对比数字为本地夹具实测，不代表平台得分。
- 不预置任何正式案例答案；`examples/` 均为合成虚构示意。
- 阈值保守默认，不冒充 Grubbs/ISO 标准；饱和上限常量仅 6 个常见值（100/1/255/1023/4095/65535）。
- XLSX/MATLAB 用标准库保守解析，公式/图表/二进制 `.mat` 不解析；PDF 仅未加密文本层。

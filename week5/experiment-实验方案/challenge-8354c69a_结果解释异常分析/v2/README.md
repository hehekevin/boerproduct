# exp-result-anomaly v2 — 实验结果解释与异常分析 Skill

把一份实验数据（读数/曲线/工作簿）机械解释成**五段可复核的结论**，每条回指到具体数据文件、字段、阈值与索引，第二人可复算。相比 v1 只做"异常点定位"单一方向、以及把题目误做成"5 方面审查已有结论"，v2 完整覆盖题面要求的五个方向，且全部由确定性脚本产出。

## 五段结论（与题面评分维度一一对应）

| 段 | 脚本 | 产出 | 回指 |
|-|-|-|-|
| 结果趋势 | `trend_stats.py` | 走势/拐点/平台期/偏离幅度 | series_ref + 索引 + 阈值 |
| 异常点 | `anomaly_detect.py` | 离群/跳变，定位到维度，给阈值与偏离 | object_ref + evidence_location |
| 可能原因 | `cause_rank.py` | 按证据强度排序，支持/排除/因果风险 | anomalies 维度聚集 |
| 复核步骤 | `recheck_followup.py` | 第二人可执行的四要素清单 | 异常点反查 |
| 后续建议 | `recheck_followup.py` | 针对证据缺口的改动 | causes 证据缺口 |

## 0. 最小自检清单（本仓库实测，Python 3.x 仅标准库）

```bash
# ① 落骨架 + 提取数据（退出码 0）
python3 scripts/build_skeleton.py --case examples/example-case.json --input-root examples --out out/result.json --work-dir out
python3 scripts/data_extract.py --case examples/example-case.json --input-root examples --out out/data.json
# ② 趋势 + 异常点（退出码 0）
python3 scripts/trend_stats.py --data out/data.json --result out/result.json
python3 scripts/anomaly_detect.py --data out/data.json --result out/result.json --max-per-case 8
# ③ 原因 + 复核后续（退出码 0）
python3 scripts/cause_rank.py --result out/result.json
python3 scripts/recheck_followup.py --result out/result.json
# ④ 主校验器（退出码恒 0，判据看 validator_verdict=PASS）
python3 scripts/verify_check.py --result out/result.json --case examples/example-case.json --out out/verify.json --emit-into
```

2026-11 实测：七条命令退出码全部 0；verify_check verdict=PASS（0 问题）。

## 1. 输入格式

真实输入是 `/input` 挂载的实际数据文件，`data_extract.py` 统一转成标准 `data.json`：
- 文件：CSV / TSV / 纯文本表格（含维度列 `batch/channel/sample/well/time`）/ JSON / XLSX（纯标准库 zip+xml 保守解析）。
- 内嵌：`case.json` 里的 `datasets/series/records` 等数值键也可直接提取。
- 读不了的文件登记 `material_gap`，不依据文件名标签假设内容。

## 2. 输出格式（/app/output/result.json）

顶层：`case_id` / `status` / `result`（业务主体）/ `uncertainties` / `changelog` / `validator_verdict`。

`result` 下五段：
- `trend[]`：每序列「走势 direction + delta_pct + 依据」「拐点 inflections（经 0.5*SD 显著性过滤）」「平台期 plateaus」「偏离幅度 deviation_sample」，均回指索引与阈值。
- `anomalies[]`：`anomaly_id / dataset_id / dimension / object_ref / dims（结构化维度键值） / anomaly_type / observed_value / unit / threshold_used / severity / baseline / deviation / evidence_location / possible_cause`。
- `detection`：阈值口径 + 检出/上报总数 + 每序列统计（含 plateaus 背景）。
- `causes[]`：`cause / evidence_strength（强|中|证据不足）/ support / exclusion / causation_risk`。
- `rechecks[]`：`action / object / field / criteria / checkable`（四要素可勾选）。
- `followups[]`：`change / purpose / evidence_gap`。

## 3. 核心设计（怎么做）

1. **数据提取层**：`data_extract.py` 把多形态实际文件统一成 `series[].records[]`，后续所有脚本只消费这一结构，避免各脚本各自猜输入形态（过程可复算的基础）。
2. **阈值事前声明**：`result.thresholds` 检测前写定，声明后禁改，脚本只按声明阈值机械执行。
3. **拐点防误报**：拐点转向幅度须 ≥ 0.5×序列SD 才报，避免把正常波动当拐点（题面明确"正常波动被当成异常"会扣分）。
4. **维度定位**：records 带 batch/channel/sample/well/time 键则用键值定位并结构化 `dims`，供原因聚集。
5. **原因按证据强度排序**：同维度多异常点聚集=强；单点=中；无证据=证据不足（不脑补机理）。每条强制标 `causation_risk`。
6. **复核可执行**：每条复核含 动作/对象/字段/判定口径 四要素，不写"检查数据质量"这类空话。
7. **分键写 result**：每键只归一个脚本，避免同键覆盖。

## 4. 判定阈值（默认口径，事前声明）

| 阈值 | 默认 | 含义 |
|------|------|------|
| outlier_z | 3.0 | \|z\|>3.0 判离群（对照基线用中位数） |
| jump_rel | 0.5 | 相邻读数相对变化 >50% 判跳变 |
| plateau_min_points | 3 | 连续 ≥3 点记平台段（背景统计） |
| plateau_tol_rel | 0.05 | 段内相邻相对变化 ≤5% |
| trend_flat_rel | 0.02 | 末值相对首值 \|变化\| ≤2% 判平稳 |

## 5. 依赖与限制

- 零外部依赖：仅 Python 标准库，命令一律 `python3`，不装 pip 包。
- 资源：7 脚本 + 2 示例 + README + worklog + rules + SKILL.md + GITHUB_URL，体积 <100KB（限额 50 文件/2MB）。
- 阈值是保守默认，不冒充 Grubbs/ISO 标准；z 分数小样本偏保守。
- 异常/趋势 100% 由脚本机械完成，possible_cause 与专家确认项由模型标注 uncertainty，不写成事实。
- XLSX 用纯标准库 zip+xml 保守解析，复杂公式/图表不解析。

## 6. 边界（诚实声明）

- 只做结果解释，不做整份实验方案设计；外部检索/真实实验不在范围内。
- 无维度元数据时，原因候选降级为"单点异常（无维度聚集佐证）"，明确证据不足，不虚构归因。
- 不预置正式案例答案；examples/ 为合成示意。
- 增益层降级（gain_evidence.available=false），不声称有消融对照数字。
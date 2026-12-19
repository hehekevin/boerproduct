# 交付前自查清单（repro-verify v2）

逐条对 `verify_check.py` 的 C1–C12，任一项不满足即按 `problems` 的 `C#:` 编号修后重跑：

- [ ] **C1** 顶层有 `case_id / status / result / claims / uncertainties`，status ∈ answered|partial|insufficient_evidence|input_error
- [ ] **C2** `result` 是非空对象
- [ ] **C3** 每个参数 `source_class` ∈ paper_explicit|code_inferred|self_set；self_set 写了理由；recomputable=false 写了 missing_for_recompute
- [ ] **C4** 每个候选 ran=true 有 run_log / ran=false 有 failure_stage；未运行候选不得有 computed_value
- [ ] **C5** 每个 metric_check 的 paper_value 与 computed_value 成对，且带 tolerance
- [ ] **C6** 指标行 recomputable=false 写了 missing_for_recompute
- [ ] **C7** `within_tolerance` 与 `|paper−computed| ≤ tolerance` 机械复算一致（true/false 双向）
- [ ] **C8** `metric_checks[].tolerance` 与 `/app/work/declared_tolerances.json` 一致（事前声明，未事后调大）
- [ ] **C9** attributions 的 attribution 合法且带 evidence 位置；verdict 与归因/缺口/容差一致（reproduced 不得有超容差行）
- [ ] **C10** 每条可复算数字（参数数值 + 指标双值 + 归因 delta）都有对应 claim；claim 含 kind/source_id/location/evidence.quote
- [ ] **C11** 每条 quote 都能在 `/input` 材料中逐字找到（不是改写/编造）；材料不可得时闸门为 skipped_not_provided，不得宣称已核对
- [ ] **C12** `result.environment.python_version` 非空且照实

另：`schema_guard.py` PASS；`gain_probe.py` verdict=pass（21/21 污染、5/5 边界）；status 与完成度一致（有 unprocessed/未跑候选 → partial）。

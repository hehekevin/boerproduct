---
name: repro-verify
description: 论文复现与方法验证技能（参数/代码/指标验算与差异归因子场景）：对包内候选数值方法实际运行，参数按"论文明确/代码推断/自行设定"三类复原并登记冲突，指标用事前声明容差机械复算对照，差异逐条归因（环境/数据/实现/论文描述不足），四级复现结论；每个可复算数字带 claims 证据链且引文在材料中逐字回证，不可复算项写明缺什么材料。Use when the task asks to verify parameters, code and metrics of supplied numerical methods against a paper with tolerance-based comparison, difference attribution, and a reproducibility verdict.
---

## 强制执行协议（最高优先级，覆盖其他流程）

1. **S0 先落骨架**：读完 /input/case.json 后第一个动作就是跑 `build_skeleton.py` 写 `/app/output/result.json` 骨架；此后任何时刻 result.json 必须存在且可解析（每次更新覆盖为最新完整状态）。
2. **语义交模型、机械交脚本**：参数归类/归因/措辞由模型判断；数字一致性、容差复算、claims 覆盖、引文逐字回证由 `verify_check.py` 机械判定，不靠自述。
3. **字段一个不缺**：output_contract 全部键 + 本文 schema 全部键；无法产出时保留键填 unknown/空数组，原因写 uncertainties，不删键不编造。
4. **不编造**：论文值逐字摘录附位置；本方计算值必须来自实际运行输出；对不上写归因，不调容差凑数；引文必须是材料里逐字存在的原句。
5. **失败也交付**：中断/失败仍写 result.json（status=partial，写明中断点与已完成部分）；校验不过也交付并如实登记 problems。
6. **退出码恒 0**：所有脚本任何路径（含参数错误、文件缺失、内容级 FAIL）退出码都是 0；结论只看报告 `verdict` 字段。**绝不因非 0 退出码中断交付。**
7. **预算保护**：模型请求 >48 次或 >700 秒即停新处理，用现有中间结果收尾（预算 64 请求 / 900 秒）。
8. **增益层降级**：`gain_probe.py` 的消融与污染自测只在剩余预算 ≥40% 时执行；不足时在 result.json 写 `gain_evidence: {"available": false, "reason": "budget_exhausted"}`，禁止挤占交付预算。

## 定位

锁定子场景：给定论文材料与包内候选数值方法（代码/脚本），核对参数与指标的原始来源、在实际运行环境跑通验算、用**事前容差**判定一致、把差异**逐条归因**、给出四级复现结论。原作者代码、物理实验、全量数据复现不在范围；缺什么登记什么。
关键词：找得齐（缺口显式登记）· 跑得对（参数按论文复原）· 对得上（事前容差机械复算）· 讲得清（归因有证据）。

## 输入与输出约定

- 输入：`/input/case.json`（论文材料 + 候选方法清单 + output_contract）、`/input` 材料（论文摘录/候选方法文件）、`/input/task.md`。**以实际文件为准。**
- 工作区 `/app/work`；最终产物 `/app/output/result.json`；中间产物 `workorder/declared_tolerances.json`、`verify_check.json`、`gain_probe.json`。
- 仅 Python 3 标准库，不装 pip 依赖；命令统一 `python3`；脚本用校验式 `find` 定位：
  `SK=$(dirname "$(find /skills /app -maxdepth 6 -type f -name verify_check.py 2>/dev/null | head -1)")；[ -f "$SK/verify_check.py" ] || SK=/skills/weekly-skill/scripts`
- 按 S0–S4 线性推进，禁止分支回环。

## 四步流程

### S0 — 自动落骨架与材料清单（1 次脚本调用，必做）
```bash
python3 <SK>/build_skeleton.py --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work
```
脚本自动：抄 output_contract 全部字段写骨架（status=partial，五字段不缺席）→ 扫描 /input 建材料清单并预填 `candidates[]`（ran=false）→ 生成 `/app/work/declared_tolerances.json` 容差声明模板。输入不可读时落 `status=input_error` 骨架并退出 0。

### S1 — 参数复原与事前容差（1 次响应）
构建 `result.parameters[]`：`{parameter, value, source_class, source_location, conflict, recomputable, missing_for_recompute}`。
- `source_class` ∈ `paper_explicit`（论文明确给出）| `code_inferred`（由代码默认值/实现推断）| `self_set`（自行设定，须在 source_location 或 conflict 写理由）。
- 正文/附录/代码默认值冲突：conflict 记双方位置与取值，**论文明确值优先**。
- `recomputable:false` 必须写 `missing_for_recompute`（缺论文哪段/哪个仓库/哪个数据文件）。
- 环境快照 `result.environment` = `{python_version, packages, seed, hardware_note}`，照实写（仅标准库写 `stdlib-only`）。
- **容差事前声明**：填 `/app/work/declared_tolerances.json`（`{"tolerances":[{"metric":"RMSE","tolerance":"±10%","basis":"论文口径/指标量级保守设定"}]}`）。**必须在任何验算之前完成，禁止事后调容差**（C8 会比对声明）。

### S2 — 候选方法实际运行（1-2 次响应）
对 `result.candidates[]` 每个候选：读入口确认调用方式 → 用复原参数**实际执行** → 记录 stdout/stderr 摘要。
- `ran=true` 填 `run_log`（含关键输出指标值）；跑不了填 `ran=false` + `failure_stage`（parse|import|run|output）+ 错误摘要。**不得跳过任一候选，不得伪造成功。**

### S3 — 指标对照与差异归因（1 次响应）
`result.metric_checks[]`：`{metric, candidate_id, paper_value, computed_value, tolerance, within_tolerance, notes, recomputable, missing_for_recompute}`。
- paper_value 逐字摘自论文（附位置）；computed_value 取自 S2 实际输出；两者必须成对。
- tolerance 取事前声明值（可带后缀，如 `±10%（事前声明）`，解析取开头 ±数值%）。
- `within_tolerance` 按 `|paper−computed| ≤ tol` 机械复算（相对容差按 |paper| 为分母），**不得手填**（C7 双向复算，true/false 任一方向矛盾都 FAIL）。
- 口径不明登记 `uncertainties.unreported`；`recomputable:false` 写明 `missing_for_recompute`；notes 注明"合成试验，非原作者复现"。
- 超容差/不一致项写 `result.attributions[]`：`{metric, delta, attribution, evidence, follow_up}`，`attribution` ∈ environment|data|implementation|paper_underspecification，`evidence` 指到具体位置。

### S4 — claims 证据链、自检与交付（1-2 次响应）
- 每个可复算数字（数值型 `parameters[].value`(recomputable≠false)、`metric_checks[]` 的 paper_value/computed_value、`attributions[].delta`）在 `claims[]` 中各一条对应条目：`{claim_id, text, kind, source_id, location, evidence:[{paragraph_id, quote}]}`；`kind` ∈ reported|inferred；quote 必须是材料中**逐字存在**的原句（C11 子串回证，抓编造）。
- 结论分级 `result.verdict`：`reproduced`（关键指标全在容差内）| `partially_reproduced`（部分在容差内）| `not_reproduced`（关键指标超容差且 attributions 非空）| `cannot_verify`（材料缺口，material_gaps 非空）。`verdict_basis` 一句话写依据。
- 自检（退出码恒 0，看 verdict）：
```bash
python3 <SK>/verify_check.py --result /app/output/result.json --case /input/case.json \
  --input-root /input --tolerances /app/work/declared_tolerances.json \
  --out /app/work/verify_check.json --emit-into
python3 <SK>/schema_guard.py --result /app/output/result.json --case /input/case.json
python3 <SK>/gain_probe.py --result /app/output/result.json --input-root /input \
  --tolerances /app/work/declared_tolerances.json --out /app/work/gain_probe.json --emit-into   # 仅剩余预算≥40%时
```
- `--emit-into` 把 `verification`（gates/checks/verdict/problems）写回 result.json；`gain_probe --emit-into` 把 `gain_evidence`（同输入机制消融 + 污染自测 + 边界）写回。verdict=fail 时按 problems 的 `C#:` 编号逐条修后重跑。

## 输出 schema（result.json — 顶层平台通用契约五字段 + verification + gain_evidence）

```json
{
  "case_id": "取自 case.json", "status": "answered | partial | insufficient_evidence | input_error",
  "result": {
    "material_gaps": [], "environment": {"python_version": "3.12.x", "packages": "stdlib-only", "seed": null, "hardware_note": "照实"},
    "parameters": [{"parameter": "degree", "value": 2, "source_class": "paper_explicit", "source_location": "§2", "conflict": null, "recomputable": true, "missing_for_recompute": null}],
    "candidates": [{"candidate_id": "A", "entry": "method_a.py::fit", "ran": true, "run_log": "RMSE=0.0312", "failure_stage": null}],
    "metric_checks": [{"metric": "RMSE", "candidate_id": "A", "paper_value": 0.031, "computed_value": 0.0312, "tolerance": "±10%（事前声明）", "within_tolerance": true, "notes": "同口径；合成试验", "recomputable": true, "missing_for_recompute": null}],
    "attributions": [{"metric": "RMSE(B)", "delta": "+60%", "attribution": "implementation", "evidence": "method_b.py:12 一阶 vs 论文 §2 degree=2", "follow_up": "改二阶重跑"}],
    "verdict": "reproduced | partially_reproduced | not_reproduced | cannot_verify", "verdict_basis": "依据一句话"
  },
  "claims": [{"claim_id": "k1", "text": "论文摘录+本方计算值+差异说明", "kind": "reported | inferred", "source_id": "…", "location": "§2 / metric_checks[0]", "evidence": [{"paragraph_id": "§2", "quote": "论文原句（逐字）"}]}],
  "uncertainties": {"unreported": [], "unverifiable": [], "conflicts": [], "human_review": [], "summary": "…"},
  "changelog": [],
  "verification": {"verdict": "pass", "gates": {"tolerance_recompute": "enforced", "tolerance_declared": "enforced | skipped_not_provided", "claims_coverage": "enforced", "quote_verbatim": "enforced | skipped_not_provided"}, "checks": [{"id": "C7", "item": "tolerance_recompute", "applied": true, "match": true}], "problems": []},
  "gain_evidence": {"method": "同输入机制消融 + 污染注入自测", "delivery_ablation": {}, "pollution_ablation": {}, "boundaries": [], "honest_note": "机制消融≠平台白板对照"}
}
```

## verify_check.py 会抓的错（C1–C12）

| 编号 | 抓什么 | 动作 |
|---|---|---|
| C1 | 契约字段缺（case_id/status/result/claims/uncertainties）、status 非枚举 | 补键 |
| C2 | result 为空或非对象 | 修 result |
| C3 | source_class 非三类枚举；self_set 无理由；recomputable=false 无 missing | 改参数行 |
| C4 | 候选 ran=false 无 failure_stage；ran=true 无 run_log；未运行候选却有 computed_value | 改 candidates/metric_checks |
| C5 | paper_value/computed_value 只填一个；缺 tolerance | 成对补齐 |
| C6 | 指标行 recomputable=false 无 missing_for_recompute | 写清缺什么 |
| C7 | within_tolerance 与 `|paper−computed|≤tol` 机械复算不一致（双向）；容差不可解析 | 按复算改正 |
| C8 | metric_checks.tolerance 与事前声明文件不一致（事后调容差）或指标未声明 | 恢复声明值/补声明 |
| C9 | attribution 非枚举/无 evidence；verdict 与归因/缺口/容差矛盾（如 reproduced 却有超容差） | 改归因或改结论 |
| C10 | 可复算数字多于 claims 条数；claim 缺 kind/source_id/location/evidence.quote | 补 claim |
| C11 | claim 引文无法在材料中逐字回证（编造/改写）；材料不可得 → `skipped_not_provided` | 换逐字原句 |
| C12 | environment 缺 python_version | 照实补 |

闸门四态：`enforced`（真跑了）/ `skipped_not_provided`（材料或声明未提供，**不得宣称已核对**）/ `skipped_ablation`（消融臂关闭）/ 未运行。

## 异常处置

| 场景 | 处置 |
|---|---|
| 仓库/原始数据不可访问 | 登记 material_gaps，对应行 recomputable=false 写 missing，verdict=cannot_verify |
| 依赖冲突/缺失 | failure_stage=import，stderr 摘要写 run_log，尝试 stdlib 替代 |
| 算力/时间不足 | 保留已跑部分，status=partial，changelog 注明截断位置 |
| 评价脚本缺失 | 自实现等价计算，口径差异登记 uncertainties.unreported |
| 结果对不上 | 逐条写归因（evidence 指到具体位置），不掩盖、不调容差 |
| 校验 FAIL | 退出码仍是 0；按 problems 的 `C#:` 逐条修后重跑，未修完照实保留 problems 交付 |
| 运行中断 | 按协议第 5 条写 result.json（status=partial，注明中断点） |

## 最小调用示例（示意，非正式结果）

`examples/` 为合成案例（demo-repro-001，标注「示意，非正式案例」），可直接自测：
```bash
python3 scripts/build_skeleton.py --case examples/example-case.json --input-root examples --out /tmp/skel.json --work-dir /tmp/wk
python3 scripts/verify_check.py --result examples/example-result.json --case examples/example-case.json \
  --input-root examples --tolerances examples/declared_tolerances.json --out /tmp/vc.json
python3 scripts/schema_guard.py --result examples/example-result.json --case examples/example-case.json
python3 scripts/gain_probe.py --selftest --out /tmp/gain.json
```

## 已知限制

- 仅验算包内候选方法：不拉外部仓库、不申请外部数据、不装 pip 依赖（stdlib-only）。
- 合成试验 ≠ 原作者复现：结论只针对候选方法与论文声明的一致性。
- 容差未在论文给出时按指标量级保守声明（declared_tolerances.json 注明"本技能声明"）。
- 引文逐字回证按空白归一化后子串匹配（不做同义/跨行改写匹配）；材料不可得时 C11 降为 skipped，不宣称已核对。
- 增益对照是**机制消融**（关 C7/C8/C10/C11 闸门）与**污染自测**，不等于平台「基础 Agent vs 参赛 Skill」的白板对照。

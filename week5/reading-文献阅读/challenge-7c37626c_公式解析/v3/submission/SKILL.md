---
name: formula-parse-r3
description: 公式解析与数学推理技能（论文公式）：从出版商 XML/MathML 公式节点还原 LaTeX（五级容错、保留来源 ID、结构保真校验），建可溯源变量表（原文定义/上下文推断/常识补充三级），推导分步标注假设与 gap，安全数值复算（相对误差≤1% 判 verified、>1% 判 conflict）；确定性校验 C1–C14（目录覆盖、结构保真、符号对账、缺失分支诚实性、coverage 计数、自检防伪）+ 增益探针（正常/退化/22 类污染/边界）。公开案例分两支：有 artifacts/publisher-source.xml（原样副本）+ artifacts/source-formulas.xml（MathML 子集、保留来源 ID）时逐节点还原；快照无公式表示/逐条预测/可复算原始数据时走真实缺失分支，只核对明确指标与条件，报 partial/insufficient_evidence，不反推公式、不把未知填 0。Use when asked to parse/explain/check equations in supplied paper materials into LaTeX with variable tables, derivations and numeric verification.
---

# formula-parse-r3 — 论文公式解析（认得准 · 讲得清 · 推得顺 · 算得回）

公式解析不是贴一段 LaTeX：每一步都有确定性脚本把「还原—变量—推导—复算—自检」串起来，
产出可复核、可复跑的 `result.json`。

## 0. 运行契约（置顶，任何情况下不违反）

- **产物非空**：`result` 的 `formulas`（缺失分支除外）、每条 `latex`、`verification`、`claims`、
  `uncertainties` 五键、`sources`、`changelog` 必须存在；兜底靠 `result_scaffold.py`。
- **status 诚实四级**：`answered` / `partial` / `insufficient_evidence` / `input_error`。
  有 `conversion!=full` 或任何 `not_recomputable` 时不得 `answered`；**缺失分支必须 `partial` 或
  `insufficient_evidence`**。
- **不编造**：公式只从源节点转换（不反推、不补公式 ID）；符号定义先查原文，查不到标
  `上下文推断`/`常识补充` 并登记 `uncertainties.human_review`；数值未知登记 `not_recomputable`
  + `missing`，**不把未知填 0**。
- **路径**：`$IN`=输入目录（含 `case.json` 与 `artifacts/`），`$WORK`=/app/work，
  `$OUT`=/app/output，`$SKILL`=/skills/weekly-skill（脚本在 `$SKILL/scripts/`）。
  最终结果写 `$OUT/result.json`。
- **所有脚本退出码恒 0**：判读看输出 JSON 的 `verdict`/`branch`/`ok`，非零退出不会发生。
- 预算 64 请求 / 900 秒：线性推进，每步落盘，不回头重做已通过步骤。

## 1. 先判分支（Step 0，必须做）

```bash
mkdir -p "$WORK" "$OUT"
python3 "$SKILL/scripts/mathml2latex.py" --discover "$IN" --out "$WORK/discover.json"
python3 "$SKILL/scripts/result_scaffold.py" scaffold --case "$IN/case.json" --out "$WORK/result.json"
```

读 `discover.json` 的 `branch`：
- **catalog**：`artifacts/publisher-source.xml`（已提供原始出版商 XML 原样副本）+ `artifacts/source-formulas.xml`
  （其中实际公式节点的派生子集，保留 MathML 分式/上下标与来源 ID；**公式目录不是线性化答案或推导**）。
  走 Step 2A。
- **missing**：原快照没有公式表示/逐条预测/可复算原始数据。走 Step 2B，**不反推公式、不填 0**。

## 2A. catalog 分支：逐节点还原 + 逐符号讲清 + 可算的算回

**Step 1 公式还原（机器转换，来源 ID 全保留）**
```bash
python3 "$SKILL/scripts/mathml2latex.py" \
  --convert "$IN/artifacts/source-formulas.xml" \
  --fallback "$IN/artifacts/publisher-source.xml" --out "$WORK/formulas_latex.json"
```
- 每个 `items[]` 原样映射进 `result.formulas[]`：
  `{formula_id, source_id, source_locator, latex, conversion, ambiguity_notes}`。
- `formula_id` 集合必须**等于**源目录节点 ID 集合（不缺、不增、不重名）；`source_locator` 保留
  `文件名#来源ID`。`conversion` 为 `partial` 时必须带 `ambiguity_notes`，`failed` 也必须带说明。
- 人工只需核对歧义（多字母下标、希腊字母映射 ρ vs p、单位正体），发现歧义改 `partial` +
  `ambiguity_notes`，不要改掉已有结构标记（`\frac`、`_{`、`^{`、`\sqrt`、`\alpha`…）。

**Step 2 变量表 + 符号对账（讲得清，机器强制）**
- 每个公式中出现的符号一行：`{symbol, latex, definition, units, range, first_defined_at, provenance}`；
  `provenance` ∈ `原文定义 | 上下文推断 | 常识补充`；`原文定义` 必须给 `first_defined_at`（§节/段落/公式号）；
  `units` 未报告写 `null` 或 `"unreported"`，不能省略键；后两类必须同时登记 `uncertainties.human_review`。
- 对账（枚举公式里出现但变量表没有的符号）：
```bash
python3 "$SKILL/scripts/symbol_audit.py" --result "$WORK/result.json" --out "$WORK/symbol_audit.json"
```
  `symbols_missing_definition` 每个符号：查原文补定义，或标推断/补充并登记；**不得跳过**。

**Step 3 推导分步（推得顺）**
- `{step_no, expression, using:[假设/近似/边界条件], depends_on:[公式号或前序步], why_valid, gap}`
- 原文跳步或只给结论 → `gap:true` 并在 `uncertainties.unreported` 登记
  （对象含 `step_no`，如 `{"type":"derivation_gap","step_no":3,"note":"…"}`），不脑补中间步。

**Step 4 数值核验（算得回）**
- 可算的：先用脚本独立复算再填
  `python3 "$SKILL/scripts/symbol_audit.py" --result "$WORK/result.json" --out "$WORK/sa.json" --recompute "1.42/3.18*100"`
  （白名单算术：数字与 `+ - * / ( ) . , % ^` 与 `pi/e`）。
- 每条：`{formula_id, inputs:[{symbol,value,units,source}], expected, computed, within_tolerance, status, missing, notes}`
  - `verified`：expected/computed 均为数值、相对误差 ≤1%、`within_tolerance:true`、inputs 非空且带 source；
  - `conflict`：相对误差 >1%、`within_tolerance:false`、把两条数值与可能原因写入 `uncertainties.conflicts`；
  - `not_recomputable`：`computed:null`、`missing:[缺什么]`（缺输入/缺原始数据，不反推不填 0）。

**Step 5 收口**
```bash
python3 "$SKILL/scripts/result_scaffold.py" ensure --result "$WORK/result.json" \
  --case "$IN/case.json" --formulas "$WORK/formulas_latex.json" --out "$OUT/result.json"
python3 "$SKILL/scripts/verify_check.py" --result "$OUT/result.json" \
  --case "$IN/case.json" --in-dir "$IN" --out-dir "$OUT" --emit-into
```
- 读 `verdict` 与 `problems`：FAIL 就按 C1–C14 提示修（通常一次），再跑一次 `--emit-into` 直到 PASS；
  仍有过不去的（如材料真缺）保持诚实 `partial`，在 `uncertainties.summary` 写清。
- 通过后（可选增益证据，catalog 分支）：`python3 "$SKILL/scripts/gain_probe.py" --result "$OUT/result.json"
  --case "$IN/case.json" --in-dir "$IN" --out-dir "$OUT" --emit-into` 写 `gain_evidence.json`。
- 最后 `python3 "$SKILL/scripts/schema_guard.py" --result "$OUT/result.json" --case "$IN/case.json"` 补契约守卫。

## 2B. missing 分支：真实缺失也要交付诚实结果

没有 `source-formulas.xml` / `publisher-source.xml` 公式节点、没有逐条预测或可复算原始数据时：
1. `formulas: []`（或只留 `conversion:"failed"` + `ambiguity_notes` 占位）；`variables: []`；
   `derivations: []` 或每步 `gap:true` 并登记。**不得产出任何猜测公式（含 LaTeX 反推）**。
2. `verification` 至少一条 `status:"not_recomputable"`、`computed:null`、`missing:[缺失对象清单]`；
   任何条目都不填 `computed`、不出现无来源的 0 值。
3. `coverage = {formulas_total:0, converted_full:0, variables_defined:0, derivation_steps:0,
   verified:0, not_recomputable:true}`；`status` = `partial` 或 `insufficient_evidence`。
4. 能做的：核对材料里**明确给出的指标与条件**（数值、单位、实验条件、页码），写进 `claims[]`
   并带 `evidence:[{paragraph_id, quote}]` 指回原文；`uncertainties.unreported`/`unverifiable`
   登记缺失对象与不可验证范围；`sources` 登记材料文件。
5. 同样跑 `ensure` → `verify_check --emit-into`（C10 专门守这条缺失分支）→ `schema_guard`。

## 3. 输出 schema（result.json）

```json
{
  "case_id": "…", "status": "answered|partial|insufficient_evidence|input_error",
  "sources": [{"source_id": "…", "file": "…", "kind": "formula_xml|publisher_xml|text_snapshot|case_meta",
               "math_nodes": 0, "sha256": "…", "note": "…"}],
  "result": {
    "formulas": [{"formula_id": "…", "source_id": "…", "source_locator": "source-formulas.xml#f1",
                  "latex": "…", "conversion": "full|partial|failed", "ambiguity_notes": null}],
    "variables": [{"symbol": "…", "latex": "…", "definition": "…", "units": "…", "range": null,
                   "first_defined_at": "…", "provenance": "原文定义|上下文推断|常识补充"}],
    "derivations": [{"step_no": 1, "expression": "…", "using": ["…"], "depends_on": ["f1"],
                     "why_valid": "…", "gap": false}],
    "verification": [{"formula_id": "…", "inputs": [{"symbol": "…", "value": 0, "units": "…", "source": "…"}],
                      "expected": 0, "computed": 0, "within_tolerance": true,
                      "status": "verified|not_recomputable|conflict", "missing": [], "notes": "…"}],
    "coverage": {"formulas_total": 0, "converted_full": 0, "variables_defined": 0,
                 "derivation_steps": 0, "verified": 0, "not_recomputable": false}
  },
  "claims": [{"claim_id": "k-01", "text": "…", "kind": "reported|inferred",
              "source_id": "…", "location": "…", "evidence": [{"paragraph_id": "…", "quote": "…"}]}],
  "uncertainties": {"unreported": [], "unverifiable": [], "conflicts": [], "human_review": [],
                    "summary": "…"},
  "changelog": [{"step": "…", "change": "…"}]
}
```
`verify_check.py --emit-into` 会在顶层追加 `self_check`（自检记录），`gain_probe.py --emit-into` 追加
`gain_evidence`（紧凑版）；二者不在 `result` 内，不改业务内容。

## 4. 校验器 C1–C14（verify_check.py，确定性）

| 检查 | 守什么 |
|-|-|
| C1 contract_complete | 顶层七键（case_id/status/sources/result/claims/uncertainties/changelog）、result 五子键、uncertainties 五键、changelog 非空、case.output_contract 字段全 |
| C2 status_honest | 四级枚举；有 failed/not_recomputable 不得 answered；缺失分支必须 partial/insufficient |
| C3 catalog_coverage | 源目录节点 ID 与 formulas 一一对应；formula_id 不重复、无目录外编造 ID；缺失分支不得有非 failed 公式 |
| C4 latex_wellformed | conversion 枚举；非空 latex；花括号配平；无残留 XML 标签；partial/failed 带 ambiguity_notes |
| C5 source_fidelity | source_id/source_locator 保留；结构保真（源 mfrac→`\frac`、msub→`_{`、msup→`^{`、msqrt→`\sqrt`、希腊字母不丢）；source-formulas ID ⊆ publisher-source ID；sources 登记源文件 |
| C6 variables_provenance | 有公式须有变量表；provenance 三级；原文定义须 first_defined_at；units 键在 |
| C7 symbol_coverage | 公式 latex 出现的符号必须有变量表定义，或在 uncertainties 登记（禁止按常识猜） |
| C8 derivations | step_no 唯一、expression/using/why_valid/depends_on/gap 齐全；gap 步已登记；有公式无推导须说明 |
| C9 verification_numeric | 非空；verified 需数值对+within_tolerance+相对误差≤1%+inputs 带 units/source；conflict 需误差>1% 且 false；not_recomputable 需 computed 为空+missing 非空 |
| C10 missing_branch_honest | 缺失分支：公式为空/failed、verification 全 not_recomputable 且无 computed、推导全 gap、coverage.not_recomputable=true/verified=0、unreported/unverifiable 非空 |
| C11 uncertainty_registration | 推断/常识补充变量、conflict 条目必须登记进 uncertainties.human_review / conflicts |
| C12 coverage_counts | 六个计数与实数一致；not_recomputable 与是否存在该类条目一致 |
| C13 self_check_truthful | `self_check` 记录的 verdict/checks_failed/checks_executed 与复算一致（防自欺、防篡改） |
| C14 outputs_claims | claims 完整（id/text/kind/source_id/location/evidence quote+locator）；sources 每项有 file；result.json ≤256KB |

## 5. 异常处置

| 情形 | 处置 |
|-|-|
| XML 有 DOCTYPE/命名实体/裸 &/< | mathml2latex 五级容错自动处理（去 DOCTYPE+实体解码+正则提块+文本降级+占位），产物非空，降级标 `partial`+`ambiguity_notes` |
| 截断/未闭合 math 块 | 正则回退 + 文本规范化（`partial`），保留 `source_locator` 与原始 ID（有则取） |
| 无 XML，但有纯文本公式 | `--text-file` 通道 B，标 `partial`（结构转换不可用） |
| 缺输入无法复算 | `not_recomputable` + `missing` 清单，不猜数值、不填 0 |
| 复算与声称不符 | `conflict`（两边数值+来源+可能原因单位/符号/舍入），登记 `uncertainties.conflicts` |
| 材料无公式表示（missing 分支） | 只核对明确指标与条件，报 `partial`/`insufficient_evidence`，不反推公式 |
| 脚本判 FAIL | 按 C 编号修一轮；仍不过则保持诚实状态并在 summary 说明 |

## 6. 本地自测（作者留痕，非正式测试）

- 合成 catalog 探针：3 源节点全部 `full`，结构标记/希腊字母/来源 ID 全对，2 verified + 1 not_recomputable，
  C1–C14 PASS 14/14（连跑 3 次稳定，含 `--emit-into` 后 C13 自检一致）。
- 增益探针：正常 14 项 PASS vs 退化（仅 C1）1 项 PASS，差 13 项；22 类污染 22/22 抓到且全部命中预期
  检查项、退化对照 0/22 漏检；缺失分支基线 PASS 14/14；单检查消融（C8/C14）与确定性/自检篡改边界全过。
- 畸形输入：截断 XML、未知实体、纯文本公式均非空产物、退出码 0。
- 最小调用示例（合成输入 + 示意输出，已标注为示例，非正式答案）见 `examples/README.md`。

## 7. 已知限制

- MathML 覆盖 mfrac/msub/msup/msubsup/msqrt/mroot/mfenced/希腊字母/常用运算符；`mtable` 矩阵
  转换有限（标 `partial`+说明）；`\begin{matrix}` 不自动生成。
- 符号对账按 Unicode 希腊字母 + 单字母 ASCII 变量；多字母缩写（如 `\mathrm{Re}`）整体不拆解，需在
  变量表整体登记；文本通道（无 XML）不保证结构层级，一律 `partial`。
- 数值复算仅在原文/材料给出输入时执行；缺输入逐条登记 `missing`，绝不反推公式或填 0。
- 公式图像需先经平台 OCR/PDF 抽取为文本或 MathML 后再走 `--text-file` / `--convert`。
- `gain_probe.py` 为作者自测探针，依赖 `examples/` 之外的合成探针数据写入临时目录；正式评分由平台对照。

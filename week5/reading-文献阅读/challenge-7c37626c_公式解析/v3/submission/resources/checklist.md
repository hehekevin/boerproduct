# 交付前核对清单（checklist.md）

## 运行前
- [ ] 已跑 `mathml2latex.py --discover "$IN"` 并读 `branch`（catalog / missing）
- [ ] 已跑 `result_scaffold.py scaffold` 落骨架（先落盘再回填）

## catalog 分支
- [ ] `mathml2latex.py --convert source-formulas.xml --fallback publisher-source.xml` 非空产物
- [ ] `result.formulas` 与源目录节点 ID 一一对应（不缺、不增、不重名）
- [ ] 每条保留 `source_id`、`source_locator`（`文件#ID`）、`latex`、`conversion`
- [ ] 结构保真：源有 mfrac/msub/msup/msqrt/希腊字母 → latex 有 `\frac`/`_{`/`^{`/`\sqrt`/`\alpha`…
- [ ] `sources` 登记 source-formulas.xml 与 publisher-source.xml（含 math_nodes/sha256/branch）
- [ ] 变量表每条有 symbol/definition/units/range/first_defined_at/provenance
- [ ] `symbol_audit.py` 的 `symbols_missing_definition` 已全部补定义或登记（不猜）
- [ ] provenance=上下文推断/常识补充 的符号已进 `uncertainties.human_review`
- [ ] 推导步有 step_no/expression/using/depends_on/why_valid/gap；gap=true 已登记
- [ ] verification 非空：verified 的 expected/computed/within_tolerance/inputs/source 齐全且相对误差≤1%
- [ ] conflict 已登记 `uncertainties.conflicts`；not_recomputable 有 missing 且 computed 为空
- [ ] coverage 六个计数与实数一致（formulas_total/converted_full/variables_defined/derivation_steps/verified/not_recomputable）
- [ ] claims 每条有 claim_id/text/kind/source_id/location/evidence(quote+paragraph_id)

## missing 分支
- [ ] `formulas: []`（或全 failed 占位 + ambiguity_notes）；不反推公式
- [ ] `derivations: []` 或全 gap=true 并登记
- [ ] `verification` 全 not_recomputable、computed 全 null、missing 非空；无无来源 0 值
- [ ] `coverage` = formulas_total 0 / converted_full 0 / variables_defined 0 / derivation_steps 0 / verified 0 / not_recomputable true
- [ ] `status` = partial 或 insufficient_evidence
- [ ] `uncertainties.unreported`/`unverifiable` 登记缺失对象；claims 只写材料明确给出的指标与条件（带 quote）

## 收口（两分支都要）
- [ ] `result_scaffold.py ensure --result … --case … --formulas … --out "$OUT/result.json"`
- [ ] `verify_check.py --result "$OUT/result.json" --case "$IN/case.json" --in-dir "$IN" --out-dir "$OUT" --emit-into` → verdict PASS（或诚实 partial 且 summary 写明）
- [ ] 再跑一次 verify_check → 仍 PASS（C13 self_check 一致）
- [ ] catalog 分支：`gain_probe.py --emit-into` → verdict PASS（正常14 vs 退化1、污染22/22、边界全 true）
- [ ] `schema_guard.py --result "$OUT/result.json" --case "$IN/case.json"` → PASS
- [ ] `result.json` ≤256KB；确实为 /app/output/result.json

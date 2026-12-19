# 最小调用示例（合成输入 + 示意输出 · 非正式案例答案）

> **声明**：以下 `example-*` 均为合成探针数据，用于说明接口与完整流程；**不是** 组织方三个固定案例的
> 任何答案或白板，示意输出须标注为示例。示例结果里的数值（1.42 W / 3.18 W / 2 kg / 3 m/s）是虚构示值。

## 文件

| 文件 | 说明 |
|-|-|
| `example-case.json` | 合成 `case.json`（含 `output_contract` 七键） |
| `example-publisher-source.xml.txt` | 合成出版商 XML 原样副本（含 DOCTYPE、命名实体 `&eta;`/`&rho;`/`&pi;`、4 个 math 节点 f1–f4） |
| `example-source-formulas.xml.txt` | 其公式节点派生子集（3 个 math 节点 f1–f3，保留 mfrac/msub/msup/msqrt 与来源 ID） |
| `example-result.json` | 按流程产出的示意 `result.json`（含 `self_check`、`gain_evidence` 紧凑版） |
| `example-verify_check.json` | `verify_check.py` 示意输出（PASS 14/14） |

## 调用顺序（catalog 分支示例）

```bash
IN=examples_dir_as_input   # 把 example-case.json 放为 case.json、两份 xml 放 artifacts/
SKILL=..                   # 提交包根目录
python3 "$SKILL/scripts/mathml2latex.py" --discover "$IN" --out work/discover.json
# → [mathml2latex] discover branch=catalog source-formulas=3 publisher-source=4
python3 "$SKILL/scripts/result_scaffold.py" scaffold --case "$IN/case.json" --out work/result.json
python3 "$SKILL/scripts/mathml2latex.py" --convert "$IN/artifacts/source-formulas.xml" \
    --fallback "$IN/artifacts/publisher-source.xml" --out work/formulas_latex.json
# → [mathml2latex] 3 个公式对象（非 full=0） → work/formulas_latex.json
#    f1 full  \eta = \frac{P_{\mathrm{out}}}{P_{\mathrm{in}}} \times 100 \%
#    f2 full  E = \frac{1}{2} m v^{2}
#    f3 full  \rho = \sqrt{\frac{A}{\pi}}
# 回填 variables / derivations / verification / claims / uncertainties / sources / coverage 后：
python3 "$SKILL/scripts/symbol_audit.py" --result work/result.json --out work/symbol_audit.json
# → {"missing_symbols": [], "unused_definitions": [], "verdict": "PASS"}
python3 "$SKILL/scripts/result_scaffold.py" ensure --result work/result.json \
    --case "$IN/case.json" --formulas work/formulas_latex.json --out out/result.json
python3 "$SKILL/scripts/verify_check.py" --result out/result.json --case "$IN/case.json" \
    --in-dir "$IN" --out-dir out --emit-into
# → {"verdict": "PASS", "checks_executed": 14, "checks_passed": 14, "checks_failed": [],
#    "counts": {"formulas": 3, "variables": 8, "derivations": 3, "verification": 3,
#               "claims": 3, "catalog_nodes": 3}, "gates": {"branch": "catalog", ...}}
python3 "$SKILL/scripts/verify_check.py" --result out/result.json --case "$IN/case.json" \
    --in-dir "$IN" --out-dir out
# → 再跑一次仍 PASS（C13 验证 self_check 记录与复算一致）
python3 "$SKILL/scripts/gain_probe.py" --result out/result.json --case "$IN/case.json" \
    --in-dir "$IN" --out-dir out --emit-into
# → {"verdict": "PASS", "baseline_passed": 14, "degraded_passed": 1, "delta_checks_passed": 13,
#    "pollutions_total": 22, "pollutions_caught": 22, "pollutions_caught_by_expected": 22,
#    "pollutions_caught_in_degraded": 0, "boundaries_pass": true}
python3 "$SKILL/scripts/schema_guard.py" --result out/result.json --case "$IN/case.json"
# → [schema_guard] PASS: 结构完整（case_id=probe-catalog-01）
```

## 示意输出片段（`example-result.json`，节选）

```json
"formulas": [
  {"formula_id": "f1", "source_id": "f1", "source_locator": "source-formulas.xml#f1",
   "latex": "\\eta = \\frac{P_{\\mathrm{out}}}{P_{\\mathrm{in}}} \\times 100 \\%",
   "conversion": "full", "ambiguity_notes": null}
],
"verification": [
  {"formula_id": "f1", "inputs": [{"symbol": "P_out", "value": 1.42, "units": "W", "source": "§1 p01 合成示值"}],
   "expected": 44.65, "computed": 44.65, "within_tolerance": true, "status": "verified"},
  {"formula_id": "f3", "inputs": [], "expected": null, "computed": null, "within_tolerance": null,
   "status": "not_recomputable", "missing": ["原文未给出面积 A 的数值，无法复算 ρ"]}
],
"coverage": {"formulas_total": 3, "converted_full": 3, "variables_defined": 8,
             "derivation_steps": 3, "verified": 2, "not_recomputable": true},
"status": "partial"
```

## 真实缺失分支示意（不反推、不填 0）

当 `--discover` 输出 `branch=missing`（无公式表示/逐条预测/可复算原始数据）时，示意结果结构：

```json
"status": "partial",
"result": {
  "formulas": [], "variables": [], "derivations": [],
  "verification": [{"formula_id": "n/a", "inputs": [], "expected": null, "computed": null,
                    "within_tolerance": null, "status": "not_recomputable",
                    "missing": ["无公式表示、无逐条预测、无可复算原始数据"]}],
  "coverage": {"formulas_total": 0, "converted_full": 0, "variables_defined": 0,
               "derivation_steps": 0, "verified": 0, "not_recomputable": true}
}
```
此结构在本地合成跑通 `verify_check.py --emit-into` → PASS 14/14（C10 守缺失分支诚实性）。

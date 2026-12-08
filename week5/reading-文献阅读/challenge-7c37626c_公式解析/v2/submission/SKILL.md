---
name: formula-parse
description: 公式解析与数学推理技能：从出版商 XML 的 MathML 节点/公式图像/纯文本还原 LaTeX（mathml2latex.py 五级容错，任何畸形输入都有非空产物），建变量表（定义位置/单位/取值范围，区分原文定义/上下文推断/常识补充），推导分步并标注假设边界；确定性符号对账（symbol_audit.py：公式出现但变量表无定义的符号强制进 gaps，绝不按常识猜）+ 安全数值复算（独立重算与相对误差判定）；材料无公式表示时按真实缺失分支报 partial/insufficient_evidence，不反推公式不补零。Use when the task asks to parse formulas in a supplied paper into LaTeX with variable tables, stepwise derivations and numeric verification.
---

# formula-parse — 公式解析（还原准 · 讲得清 · 推得顺 · 算得回）

公式解析不是"贴一段 LaTeX"。本技能的四个硬核判定，每一关都有确定性脚本兜底：

- **认得准**：`mathml2latex.py` 机器还原 MathML（分式/上下标/括号层级/希腊字母），五级容错保证任何输入都有非空 LaTeX。
- **讲得清**：变量表每个符号可指回原文；`symbol_audit.py` 把「公式里出现、但变量表没定义的符号」**机器枚举出来**——这些符号不得按常识猜含义，要么补原文定义，要么显式标「上下文推断/常识补充」并进 `uncertainties.human_review`。
- **推得顺**：关键推导拆成可检查步骤，每步标假设/近似/边界条件与跨公式引用。
- **算得回**：可计算公式代入数值；`symbol_audit.py --recompute` 安全重算，相对误差 >1% 判 conflict。

## 0. 运行契约（置顶，任何情况下不违反）

- **产物非空是生命线**：`result.json` 的 `result` 字段、每条公式 `latex`、`claims`、`verification` 数组——任何分支都不得为空串/null/空数组。兜底由 `result_scaffold.py` 强制。
- **status 诚实四级**：`answered`/`partial`/`insufficient_evidence`/`input_error`。不许用完整状态掩盖缺失。
- **不编造、不猜符号含义**：推导结果、核验数值来自计算或原文；公式中无定义的符号不得按常识补定义（先查原文，查不到才标推断并登记）。
- **路径约定**：平台运行时提供输入（`/input/case.json` 与材料）与输出目录；`$IN`=输入目录，`$WORK`=工作目录，`$OUT`=输出目录，`$SKILL`=Skill 安装根目录（脚本在其 `scripts/` 子目录）。以平台运行说明为准替换实际路径。
- **所有脚本退出码恒 0**（含参数错误/读取失败）：内容级 FAIL 只写进报告，绝不中断交付——非零退出会被判整跑失败（0 分）。
- 预算：64 次模型请求 / 900 秒。线性推进，不回跳；预算过半立即定稿交付当前结果。

## 1. 线性五步

### Step 1 — 读题盘点，落骨架
```bash
mkdir -p "$WORK" "$OUT"
head -c 4000 "$IN/case.json"
python3 "$SKILL/scripts/result_scaffold.py" scaffold --case "$IN/case.json" --out "$OUT/result.json"
```
- 识别案例类型：C01/C03 类（提供 `publisher-source.xml` + `source-formulas.xml`）→ 完整还原；
  C02 类（确无公式表示/逐条预测/可复算数据）→ 真实缺失分支，照常写全字段并报 `partial` 或
  `insufficient_evidence`，不反推公式、不把未知填 0。

### Step 2 — 公式对象还原（MathML 优先，五级容错）
```bash
python3 "$SKILL/scripts/mathml2latex.py" \
    --convert "$IN/artifacts/source-formulas.xml" \
    --fallback "$IN/artifacts/publisher-source.xml" --out "$WORK/formulas_latex.json"
# 无 XML 时：python3 "$SKILL/scripts/mathml2latex.py" --text-file "$WORK/formulas_raw.txt" --out "$WORK/formulas_text.json"
```
- 人工校对：上下标层级、括号配对、希腊字母映射（ρ vs p）、单位正体（\mathrm）、多字母下标。
  发现歧义改 `conversion:"partial"` + `ambiguity_notes`。校对完回填 `formulas` 数组。

### Step 3 — 变量表 + 符号对账 + 推导分步
- **变量表**：每个符号一行 `{symbol, latex, definition, units, range, first_defined_at, provenance}`；
  `provenance` ∈ `原文定义 | 上下文推断 | 常识补充`，后两类必须显式标注。
- **符号对账（机器强制，讲得清）**：
```bash
python3 "$SKILL/scripts/symbol_audit.py" --result "$OUT/result.json" --out "$WORK/symbol_audit.json"
```
  把 `symbols_missing_definition` 的每个符号逐一处理：原文能查到定义 → 补进 `variables`；
  查不到 → 标 `上下文推断`/`常识补充`（并进 `uncertainties.human_review`），或进
  `uncertainties.unreported`。**不得跳过**——这是"讲得清"的直接防线下。
- **推导分步**：`{step_no, expression, using, depends_on, why_valid, gap}`；原文跳步标 `gap:true`
  并列入 uncertainties，不脑补。回填 `variables` 与 `derivations` 后覆盖 result.json。

### Step 4 — 数值核验（必做，算得回）
- 对每个可计算公式：`{formula_id, inputs[带单位与来源], expected(原文值), computed(独立复算值),
  within_tolerance, status, missing, notes}`。
- 独立复算优先用脚本：
```bash
python3 "$SKILL/scripts/symbol_audit.py" --result "$OUT/result.json" \
    --out "$WORK/symbol_audit.json" --recompute "(3.18-1.42)/1.42*100"
```
- 相对误差 >1% 标 `conflict`（写两边数值与可能原因：单位/符号/舍入），不凑数。
- 缺输入的逐条 `status:"not_recomputable"` + `missing` 清单。C02 类放一条 not_recomputable
  占位并注明真实缺失分支。
```bash
python3 "$SKILL/scripts/formula_check.py" --result "$OUT/result.json" --case "$IN/case.json" --out "$WORK/formula_check.json"
```

### Step 5 — 非空兜底 + 结构校验 + 落盘
```bash
python3 "$SKILL/scripts/result_scaffold.py" ensure --result "$OUT/result.json" \
    --case "$IN/case.json" --out "$OUT/result.json"
python3 "$SKILL/scripts/schema_guard.py" --result "$OUT/result.json" --case "$IN/case.json"
```
- `ensure` 自动修补空缺（verification 空补 not_recomputable、claims 空补说明性 claim、status 非法补 partial）。
- 任一校验 FAIL 不中断交付：修一轮，修不好在 `uncertainties` 如实记录后照常交付。

## 2. 输出 schema（result.json）

```json
{
  "case_id": "…",
  "status": "answered | partial | insufficient_evidence | input_error",
  "result": {
    "formulas": [
      {"formula_id": "…", "source_locator": "publisher-source.xml#f2 / Eq.(3) §3.1",
       "latex": "…", "conversion": "full | partial | failed", "ambiguity_notes": null}
    ],
    "variables": [
      {"symbol": "…", "latex": "…", "definition": "…", "units": "…", "range": "…",
       "first_defined_at": "…", "provenance": "原文定义 | 上下文推断 | 常识补充"}
    ],
    "derivations": [
      {"step_no": 1, "expression": "…", "using": ["假设"], "depends_on": ["Eq.(1)"],
       "why_valid": "…", "gap": false}
    ],
    "verification": [
      {"formula_id": "…", "inputs": [{"symbol": "…", "value": 0, "units": "…", "source": "原文"}],
       "expected": null, "computed": null, "within_tolerance": null, "notes": "…",
       "status": "verified | not_recomputable", "missing": []}
    ],
    "coverage": {"formulas_total": 0, "converted_full": 0, "variables_defined": 0,
                 "derivation_steps": 0, "verified": 0, "not_recomputable": false}
  },
  "claims": [{"claim_id": "…", "text": "…", "kind": "reported | inferred",
              "source_id": "…", "location": "…", "evidence": [{"paragraph_id": "…", "quote": "…"}]}],
  "uncertainties": {"unreported": [], "unverifiable": [], "conflicts": [],
                    "human_review": [], "summary": "…"},
  "changelog": [{"step": "…", "change": "…"}]
}
```

## 3. 校验器会抓的错
- **formula_check.py**：result 空；conversion=full 但 latex 空；partial 缺 ambiguity_notes；
  provenance 非法/原文定义缺 first_defined_at；verification 空；expected/computed 只填一个；
  within_tolerance 与相对误差 5% 冲突；claims 空或缺 evidence；gap 未列 uncertainties；编造检测。
- **symbol_audit.py**：公式出现但变量表无定义的符号（强制 gaps）；相对误差 >1% 判 conflict；
  recompute 安全求值（仅算术 + pi/e，拒绝任意代码）。

## 4. 最小调用示例
见 README.md「最小示意示例」（合成输入 + 示意输出，标注为示例，非正式答案）。

## 5. 已知限制
- MathML 覆盖常见结构（mfrac/msup/msub/msubsup/msqrt/mroot/mfenced/希腊字母/常用运算符）；
  mtable 大矩阵可能 partial（显式标注）。
- 五级容错覆盖 DOCTYPE、命名/数字实体、裸 &/<、自闭合与截断 math 块；极端畸形走文本拼接通道。
- 数值核验只在原文给出足够输入时逐项执行；缺输入逐条登记 missing，不反推公式。
- 符号对账的"符号"指单字符 ASCII 标识符与 Unicode 希腊字母；多字母缩写（如 Re、Pr）需在变量表
  整体登记，脚本不拆解。
- 公式图像输入需先经平台 OCR/PDF 工具转文本或 MathML，再走通道 B。
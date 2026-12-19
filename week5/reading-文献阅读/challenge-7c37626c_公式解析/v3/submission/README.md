# formula-parse-r3（challenge-7c37626c v3）— 使用说明

围绕「公式解析与数学推理」的可执行 Skill：对论文材料完成 **公式还原（MathML→LaTeX，五级容错、
保留来源 ID）→ 变量表（原文定义/上下文推断/常识补充）→ 推导分步（假设/依赖/gap）→ 数值复算
（≤1% verified、>1% conflict、缺输入 not_recomputable）**，并用确定性校验 C1–C14 与增益探针守住
「认得准 / 讲得清 / 推得顺 / 算得回」。

公开案例分两支（题面「本版明确的共同输入与可评范围」）：
- **catalog**：`artifacts/publisher-source.xml`（原样副本）+ `artifacts/source-formulas.xml`（MathML 派生子集、
  保留分式/上下标/来源 ID）；公式目录不是线性化答案或推导，必须逐节点转换并保留 `source_id`/`source_locator`。
- **missing**：原快照无公式表示/逐条预测/可复算原始数据；只核对明确指标与条件，报
  `partial`/`insufficient_evidence`，**不反推公式、不把未知填 0**。

## 文件清单（21 个文本文件，纯标准库，零第三方依赖）

| 文件 | 作用 |
|-|-|
| `SKILL.md` | Skill 本体：运行契约置顶、分支判定、Step 0–5 流程、schema、C1–C14 表、异常表、限制 |
| `scripts/mathml2latex.py` | 分支发现 `--discover`、`--scan`、`--convert`（MathML→LaTeX 五级容错、保留来源 ID/locator/tags/greek）、`--text-file` 通道 B |
| `scripts/symbol_audit.py` | 符号对账（extract_symbols 剔除 `\mathrm{}` 文本与多字母上下标）+ 白名单安全复算 `safe_eval` |
| `scripts/verify_check.py` | 确定性总校验 C1–C14 + 分支门控 + `--ablate` + `--emit-into`（写 self_check/verification.md） |
| `scripts/check_result.py` | 兼容入口（等价 verify_check） |
| `scripts/gain_probe.py` | 增益/鲁棒性探针：正常 vs 退化双跑（14 vs 1）+ 22 类污染 + 缺失分支/消融/确定性/自检边界 |
| `scripts/result_scaffold.py` | `scaffold` 落骨架 + `ensure` 非空兜底（补 `sources`，可 `--formulas` 回填转换源元数据） |
| `scripts/schema_guard.py` | 输出契约守卫（case_id + output_contract 全字段 + 业务 schema） |
| `references/formula-rules.md` | 分支规则、结构保真对照表、符号三级分类、复算规则、推导格式、异常降级表 |
| `resources/result-template.json` | result.json 完整字段模板（含 sources/self_check 说明） |
| `resources/checklist.md` | 交付前核对清单（catalog / missing 两套 + 收口 + 探针） |
| `examples/README.md` | 最小调用示例（合成输入 + 示意输出，标注示例非正式答案） |
| `examples/example-case.json` | 合成 case.json（含 output_contract 七键） |
| `examples/example-publisher-source.xml.txt` | 合成出版商 XML 原样副本（DOCTYPE/命名实体/f1–f4） |
| `examples/example-source-formulas.xml.txt` | 其公式节点派生子集（f1–f3，保留 MathML 结构与来源 ID） |
| `examples/example-result.json` | 示意 result.json（含 self_check、gain_evidence） |
| `examples/example-verify_check.json` | 示意 verify_check 输出（PASS 14/14） |
| `README.md` | 本文件（调用步骤、输入输出、v2→v3 对照、数据格式、限制） |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果（含 v2→v3 实测证据） |
| `worklog.md` | 历史诊断、v3 方案、本地实测记录 |
| `GITHUB_URL.txt` | 公开作品链接（第一行）+ `SKILL.md`（第二行） |

## 环境与调用（完整流程）

```bash
# 0) 分支发现 + 骨架（先落盘）
python3 "$SKILL/scripts/mathml2latex.py" --discover "$IN" --out "$WORK/discover.json"
python3 "$SKILL/scripts/result_scaffold.py" scaffold --case "$IN/case.json" --out "$WORK/result.json"
# 1) catalog 分支：公式还原（missing 分支跳过）
python3 "$SKILL/scripts/mathml2latex.py" --convert "$IN/artifacts/source-formulas.xml" \
    --fallback "$IN/artifacts/publisher-source.xml" --out "$WORK/formulas_latex.json"
# 2) 回填 formulas/variables/derivations/verification/claims/uncertainties 后：符号对账
python3 "$SKILL/scripts/symbol_audit.py" --result "$WORK/result.json" --out "$WORK/symbol_audit.json"
#    复算示例：--recompute "1.42/3.18*100"
# 3) 非空兜底 + 确定性自检（FAIL 按 C 编号修一轮后再跑）
python3 "$SKILL/scripts/result_scaffold.py" ensure --result "$WORK/result.json" \
    --case "$IN/case.json" --formulas "$WORK/formulas_latex.json" --out "$OUT/result.json"
python3 "$SKILL/scripts/verify_check.py" --result "$OUT/result.json" \
    --case "$IN/case.json" --in-dir "$IN" --out-dir "$OUT" --emit-into
python3 "$SKILL/scripts/verify_check.py" --result "$OUT/result.json" \
    --case "$IN/case.json" --in-dir "$IN" --out-dir "$OUT"
# 4) 可选增益探针（catalog 分支、verify PASS 后）
python3 "$SKILL/scripts/gain_probe.py" --result "$OUT/result.json" \
    --case "$IN/case.json" --in-dir "$IN" --out-dir "$OUT" --emit-into
# 5) 契约守卫
python3 "$SKILL/scripts/schema_guard.py" --result "$OUT/result.json" --case "$IN/case.json"
```

所有脚本**退出码恒 0**，判读看输出 JSON 的 `verdict` / `branch` / `ok`。`$IN`=/input、`$WORK`=/app/work、
`$OUT`=/app/output、`$SKILL`=/skills/weekly-skill。

## 输入输出

- 输入：`case.json`（含 `output_contract`）+ `task.md` + `artifacts/`（catalog：`publisher-source.xml`、
  `source-formulas.xml`；missing：可能只有文本快照）。
- 输出：`result.json` 顶层 `case_id / status / sources / result / claims / uncertainties / changelog`；
  `result` 内 `formulas / variables / derivations / verification / coverage`；`--emit-into` 追加
  `self_check`（内容级自检记录）与紧凑 `gain_evidence`（`result` 内业务内容不改）。

## v2 → v3 诊断对照（实测）

| 维度 | v2 | v3 | 实测证据 |
|-|-|-|-|
| 来源 ID / 目录守恒 | 无校验 | C3 目录 ID 一一对应；C5 保留 source_id/locator、source-formulas ⊆ publisher-source | 缺节点/编造 ID 污染 2/2 抓到 |
| 结构保真（认得准） | 只查 latex 非空 | C5 源 mfrac→`\frac`、msub→`_{`、msup→`^{`、msqrt→`\sqrt`、希腊字母不丢 | 结构错误污染被抓（06_structure_fidelity_wrong_latex） |
| 退出码契约 | 宣称恒 0 但实际 1/2/3 | 全部脚本恒 0 | 无参数/坏文件/校验失败实测 rc=0 |
| gap 登记 | blob 含 "gap" 即放行 | C8 按 step_no 精确登记 | 13_derivation_gap_unregistered 被抓 |
| 缺失分支 | 无专门守门 | C10 6 条硬规则（无公式还原/无 computed/全 gap/coverage/status/登记） | 20–22 三类污染 3/3 抓到；干净缺失基线 14/14 |
| 数值自洽 | 5% 粗判 | C9 ≤1% verified / >1% conflict / within_tolerance 与误差一致 | 15_within_tolerance_faked、16_conflict_unregistered 抓到 |
| 自检防伪 | 无 | C13 self_check 记录与复算一致 | 18_self_check_tampered 被抓；emit 后连跑 3 次 PASS |
| 增益可验证 | 无 | gain_probe：14 vs 1（差 13），22/22 污染、0/22 退化漏检、边界全过 | 本地实测 verdict PASS |
| 文档/示例 | 无 SUBMISSION.md、无 case 示例 | SUBMISSION.md + examples（case/xml/result/verify）+ checklist + template | pre_submit_check ok |

## 数据格式约定

- 符号：`symbol` 用 Unicode 希腊字母（η/ρ/π）或单字母 ASCII；多字母缩写（`Re`）整体登记。
- 定位：`first_defined_at` / `source_locator` / `claims.location` 用 `§节 段落` 或 `文件#ID`。
- 数值：`expected`/`computed` 必须同为数值；相对误差 ≤1%；单位不一致只标不换算。
- 不确定性五键：`unreported / unverifiable / conflicts / human_review / summary`（summary 非空）。

## 异常处理与自查

- 五级容错链 + 通道 B 保证畸形输入非空产物（降级标 `partial`+`ambiguity_notes`）。
- `verify_check.py` 的 `problems` 前缀 `C1:`…`C14:` 直接定位问题；`verification.md` 给人看。
- `gain_probe.py` 漏检/边界失败会打印明细；`gain_evidence.json` 为完整证据。
- 失败自查顺序：`discover.json` 分支 → 转换 notes/warnings → `symbol_audit.json` → `verify_check.json`
  → `gain_evidence.json` → `schema_guard`。

## 最小调用示例

见 `examples/README.md`（合成输入 + 示意输出，明确标注为示例，非正式案例答案）。

## 已知限制

- MathML 覆盖常见结构（mfrac/msub/msup/msubsup/msqrt/mroot/mfenced/希腊字母/常用运算符）；mtable 大矩阵
  可能 `partial`（标 ambiguity_notes）；`\begin{matrix}` 不自动生成。
- 文本通道（无 XML）不保证结构层级，一律 `partial`；公式图像需先经平台 OCR/PDF 抽成文本或 MathML。
- 数值复算只在原文/材料给出输入时执行；缺输入逐条 `not_recomputable` + `missing`，绝不反推或填 0。
- 符号对账只覆盖 Unicode 希腊字母与单字母 ASCII 变量；文本/字体命令内多字母内容整体不拆。
- 三个固定案例由平台提供，本包不预置任何正式案例答案；`gain_probe.py` 为本地合成探针，不冒充平台评分。

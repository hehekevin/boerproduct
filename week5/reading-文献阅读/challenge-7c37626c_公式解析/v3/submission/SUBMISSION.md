# SUBMISSION — 论文公式解析、推导与复算（formula-parse-r3 / v3）

## 好任务：解决什么真实问题，为什么值得做

读论文公式最常见的四种翻车，恰好对应题面四问：
**认得不准**（把 `\frac{P_{out}}{P_{in}}` 压成 `P_out/P_in`，上下标/括号层级/希腊字母错位，或干脆跳过出版商 XML 的
命名实体与 DOCTYPE 导致解析失败、产物为空）、**讲不清**（公式里出现 5 个符号，变量表只给 3 个，其余按常识猜）、
**推不顺**（跳步不标假设/近似/边界，读者无法判断这步为何成立）、**算不回**（声称 44.65% 却没人独立复算，
误差 50% 还标「已验证」）。更隐蔽的一类是**缺失冒充完整**：原快照没有公式表示、没有逐条预测或可复算原始数据，
却被反推一条公式、或把未知填 0，写成「已完整复现」。

本题给出两个真实输入分支：两个案例带 `artifacts/publisher-source.xml`（已提供原始出版商 XML 的原样副本）与
`artifacts/source-formulas.xml`（其中实际公式节点的派生子集，保留 MathML 分式/上下标与来源 ID；**公式目录
不是线性化答案或推导**）；另一个案例的原快照没有公式表示/逐条预测/可复算原始数据，是真实缺失分支。
把「公式还原→变量溯源→推导分步→数值复算→确定性自检」做成可复核、可复跑、对两支输入都诚实的最小工程产物，
既有真实科研阅读价值，也能被其他 Agent/研究者直接复用。

## 好作品：方案怎么用，关键流程、输入输出与适用条件

**Skill 名称** `formula-parse-r3`（`SKILL.md` 有效 YAML frontmatter，纯文本、零第三方依赖、≤8 脚本）。

**输入**：`/input/case.json`（含 `output_contract`）+ `task.md` + `artifacts/`；**输出**：`/app/output/result.json`
（顶层 `case_id/status/sources/result/claims/uncertainties/changelog`；`result` 内
`formulas/variables/derivations/verification/coverage`）及可选 `verification.md` / `verify_check.json` /
`gain_evidence.json`。

**线性流程（预算内 ≤ 6 个命令）**：
0. `mathml2latex.py --discover "$IN"` 判 `catalog` / `missing`；`result_scaffold.py scaffold` 先落骨架。
1. `catalog`：`mathml2latex.py --convert source-formulas.xml --fallback publisher-source.xml` —— 五级容错
   （标准解析→去 DOCTYPE+命名实体解码→正则提块→文本规范化→占位），每个节点保留 `formula_id / source_id /
   source_locator / mathml_tags / greek`，结构标记（`\frac`、`_{`、`^{`、`\sqrt`、希腊字母）供保真对照。
2. 回填变量表（`原文定义|上下文推断|常识补充` 三级，原文定义必带 `first_defined_at`）；`symbol_audit.py`
   机器枚举公式出现但无定义的符号 → 补定义或登记 `human_review`，不按常识猜。
3. 推导分步（`step_no/expression/using/depends_on/why_valid/gap`，gap 须登记）；数值核验
   （`verified` 需相对误差 ≤1% + `within_tolerance:true` + inputs 带 units/source；`conflict` 需 >1% 且 false
   并登记；`not_recomputable` 需 `computed:null` + `missing`）。
4. `missing` 分支：`formulas:[]`、推导全 gap 或空、verification 全 `not_recomputable` 且无 computed、
   `coverage.not_recomputable:true/verified:0`、`status=partial|insufficient_evidence`，只核对明确指标与条件。
5. `result_scaffold.py ensure` → `verify_check.py --emit-into`（C1–C14 + 分支门控 + 自检记录）→ 再跑一次确认
   C13 自检一致 → （catalog 可）`gain_probe.py --emit-into` → `schema_guard.py`。

**适用条件**：论文 XML（含 MathML）/纯文本公式/公式图像的 OCR 文本；单篇或多公式解析、变量溯源、推导说明、
数值复算、缺失数据诚实报告。**不适用**：需要完整矩阵/多行对齐排版（`mtable` 仅 `partial`）、需作者私有原始数据
才能复算的条目（按 `not_recomputable` 登记）。

## 好效果：有无对比与实测证据（作者本地合成探针，非平台评分）

**1) 相对 v2 的确定性校验能力（核心增益，可复跑）**
- 正常 catalog 合成探针：`verify_check` **PASS 14/14**（3 公式/8 符号/3 推导/3 核验/3 断言全过，
  含 `--emit-into` 后连跑 3 次稳定，C13 自检一致）。
- 退化对照（禁用 C2–C14，仅留 C1 结构底线）：**1/14 PASS** → 检出能力差 **13 项**。
- 22 类污染反例（19 类 catalog + 3 类缺失分支，逐项只破坏一个语义面）：**22/22 被抓、22/22 命中预期检查项**；
  同一批污染在退化对照下 **0/22 被抓**。覆盖：缺目录公式、编造公式 ID、latex 空、花括号不配平、partial 缺说明、
  结构保真失败、来源定位缺失、来源 ID 缺失、provenance 非法、原文定义缺定位、符号无定义未登记、推断未登记、
  gap 未登记、推导缺 why_valid、within_tolerance 造假、conflict 未登记、coverage 计数造假、self_check 篡改、
  claims 缺证据、缺失分支填 0、缺失分支反推公式、缺失分支冒充 answered。
- 边界：干净 catalog 基线 14/14、干净缺失分支基线 14/14、单检查消融（只破坏 C8/C14 后 `--ablate` 该项仍
  PASS 13/13）、重复运行结论一致、self_check 篡改被 C13 抓。`gain_probe` 自身 `verdict=PASS`。

**2) 相对 v2 修复的真实缺陷**
- v2 宣称「所有脚本退出码恒 0」但 mathml2latex/formula_check/schema_guard 实际返回 1/2/3 → v3 全部恒 0
  （无参数、坏文件、校验失败实测 rc=0，判读走 JSON）。
- v2 无来源 ID/子集守恒、无结构保真检查 → v3 C3/C5 强制 `source_id`+`source_locator` 保留、公式 ID 与源目录
  一一对应、`source-formulas ⊆ publisher-source`、`mfrac→\frac` 等结构标记对照源节点。
- v2 无缺失分支守门 → v3 C10 明确禁止反推公式/填 0/冒充 answered，缺失基线 14/14。
- v2 `formula_check` 的 gap 检查「blob 含 gap 即放行」→ v3 C8 按 `step_no` 精确登记。
- v2 符号抽取会把 `\mathrm{out}` 等文本里的字母误当符号、遗漏 Unicode 希腊字面量 → v3 剔除文本命令与多字母
  上下标、Unicode 希腊字母正确转 `\alpha...`；示例中 `η/ρ/π` 与 `P_out/P_in` 全部对账通过。
- 畸形输入：截断 XML→`partial` 非空文本规范化；未知实体→非空；纯文本→通道 B `partial`；`--discover` 无
  artifacts→`missing`。均非空产物、退出码 0。
- 文档/示例：新增 `SUBMISSION.md`、`examples/`（合成 case + publisher/source XML + result + verify 输出 +
  README）、`resources/{result-template.json, checklist.md}`、`references/formula-rules.md` 更新。

**3) 诚实边界**
- 以上为作者本地合成探针（probe-catalog-01 / probe-missing-02），**不是**组织方固定案例的正式结果，不含任何
  平台评分；正式对照由平台 3 案例 × 3 次运行生成。
- 不预置任何案例答案；所有脚本零第三方依赖、纯 UTF-8 文本，提交包 21 个文件、单文件 ≤500KB、总量 ≤2MB。

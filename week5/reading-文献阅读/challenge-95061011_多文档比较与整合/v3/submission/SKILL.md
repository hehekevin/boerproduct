---
name: doc-compare-r5
description: Multi-document comparison and synthesis skill (r5, script-first, paragraph-verifiable). Reads /input/comparison-workorder.json and every supplied corpus document (PDF/txt/md/csv/json), builds a paragraph-level index with stable paragraph_id and grep lookup, extracts a common-field comparison matrix bound to exact source_document_id + paragraph_id + verbatim quote, verifies every quote against the original corpus, tests comparability on six dimensions (task, metric, units, material, pollutant, budget) before any quantitative synthesis, keeps all not_reported and not_comparable cells, refuses pooling of unlike datasets/dyes/materials/conditions (pooled always false), produces pairwise verdicts with dual-document quotes, attributes conflicts to concrete condition/material/metric/pollutant differences, renders comparison_matrix.md/csv, fills every output_contract field, and runs a 14-check ablation-capable validator (C1–C14) plus a gain probe (normal vs degraded, 17 injected pollutions + boundary cases). Pure Python standard library; deterministic steps cost zero model requests. Use when a task asks to compare, align, synthesize or contrast multiple research papers into a common-field comparison matrix with per-cell provenance, pairwise verdicts, comparability gating and conflict attribution.
---

# doc-compare-r5 — 多文档比较与整合（可逐字回证 · 六维可比性门控）

一句话：**字段先对齐、引文逐字回证、可比性先过闸、冲突归因到维度、不混池不编造**。
机械活（语料索引、引文回证、矩阵组装、六维可比性、冲突候选、渲染、契约补齐、14 项核验、增益双跑）全部交给确定性脚本（0 模型请求）；模型预算只留给「逐格语义抽取 + pairwise 裁决 + 冲突归因 + 综合与不确定性」。

脚本目录记为 `<skills>`：评测安装后在 `/skills/weekly-skill`，本地提交包为 `/app/submission`。下文命令统一写 `<skills>/scripts/...`。

## 强制执行协议（最高优先级，先读完本节）
1. **第 0 步先落骨架**：读完 `/input/case.json`、`task.md`、`/input/comparison-workorder.json` 后，第一个落盘动作就是跑 `build_skeleton.py`，产出含 `case_id` + `output_contract` 全键的 `/app/output/result.json`（`status=partial`）。此后任何时刻 result.json 必须存在且可解析。
2. **语料先索引，段落号必须来自脚本**：第二步跑 `doc_index.py` 生成 `/app/work/corpus.json` 与 `/app/work/paragraphs.tsv`；所有 `paragraph_id` 只能引用其中的编号（`p<页>-<段>`，PDF/文本皆同）。找证据用 `doc_index.py --grep`，不得凭空发明段落号。
3. **逐格引文逐字回证**：每格 `evidence.quote` 必须从 `paragraphs.tsv`/`corpus.json` 的该段原文**连续复制**（不改写、不翻译、不加省略号），`evidence.source_document_id` 必须等于格子的文档，`paragraph_id` 必须是对应段落。`extract_check.py` 回证不过关（`ok:false`）不得进入引擎：按 `errors` 逐条修 `papers.json` 后重跑，直到 `ok:true`。
4. **引擎先行，模型只裁决**：矩阵、六维可比性、方向/数值冲突候选一律由 `compare_engine.py --matrix/--comparable/--conflicts` 产出（0 请求）；**不许手写 matrix 或 comparability**。引擎产物经模型补齐 pairwise / synthesis / claims / uncertainties 后再由脚本渲染与补齐契约。
5. **不混池、不丢格、不把未报告写成事实**：
   - `pooled` 恒 `false`；仅当六维 verdict 全部 `full` 时 `quantitative_pooling_allowed=true`，否则只能在同一口径等价类内比较；
   - 不同染料/材料/数据集/条件/口径绝不合并、平均或排序；
   - `not_reported` 格保留（`value` 置空，不填猜测值）；`not_comparable` 格保留原值并写 `incomparable_reason`；两者都必须在 `uncertainties` 登记；
   - 结论方向/强度以原文为准，不放大、不替作者下结论。
6. **交付闭环**：`extract_check`（ok）→ 引擎三件套 → 模型补齐 → `--finalize` 补契约 → `--render` 出 md/csv → `verify_check` 14 项（必须 PASS，FAIL 按清单修后重跑）→ `gain_probe --emit-into`（写增益证据）→ 再跑一次 `verify_check` 确认仍 PASS。
7. **失败也交付、预算保护**：任何中断都保留 result.json（`status=partial/failed` + `status_reason` 写清中断位置与可人工接管点）。脚本退出码恒 0（判据看 JSON 的 `ok/verdict`）；模型请求 ≥48 次或运行 ≥700 秒时停止新增抽取，用现有结果收尾。

## 输入与输出契约
- 输入：`/input/case.json`（`case_id` + `output_contract`）、`/input/comparison-workorder.json`（`documents[]` 含 `source_document_id`/`file`、`fields[]`、`comparison_dimensions[]`）、`/input` 下全部语料文档（PDF/文本）、`task.md`。一切以实际文件为准；不依据文件名或标签臆造内容。
- 工作区 `/app/work`；产物 `/app/output`。
- 预算：64 模型请求 / 900 秒 / 单响应 16384 token；纯 Python 3 标准库，无需安装第三方包。

## 交付物（都在 /app/output）
| 文件 | 说明 |
|---|---|
| `result.json` | `case_id` + `output_contract` 全键 + `status/status_reason` + `result{field_dictionary,matrix,pairwise,comparability,synthesis,coverage,gain_evidence}` + `claims` + `uncertainties` + `changelog` + `verification` |
| `comparison_matrix.md` | 人读比较矩阵：行=字段（含定义），列=文档；每格 `值 [单位] (status; paragraph_id@doc)`；附可比性 JSON |
| `comparison_matrix.csv` | 格级明细：`field_id,definition,source_document_id,value,units,context,cell_status,paragraph_id,quote,incomparable_reason` |
| `verification.md` | 14 项核验结果、门控、问题清单（verify_check 生成） |
| `verify_check.json` / `gain_evidence.json` | 机读核验报告 / 增益双跑明细 |
| 中间件（/app/work） | `corpus.json`、`paragraphs.tsv`、`papers.json`、`papers_checked.json`、`extract_report.json`、`matrix_raw.json`、`comparable_raw.json`、`conflicts_raw.json` |

## 八步流程（按序执行，脚本 0 请求）
### Step 0 — 落骨架（必做）
```bash
python3 <skills>/scripts/build_skeleton.py --case /input/case.json \
  --input-root /input --out /app/output/result.json --work-dir /app/work
```
- 自动发现 `comparison-workorder.json`（或 `comparison_workorder.json`/`workorder.json`）；`output_contract` 兼容 dict/list/字符串；缺失时回退 5 个核心键并写入 `result.changelog`。
- 产出 `work/ledger.json`（契约字段、workorder、文档、字段、维度）、`work/workorder.json`（规范化后的 documents/fields/dims）。
- 若 `/input` 下没有工单文件：按 `task.md` 的字段与 `ledger` 回退默认 14 字段，并在 `uncertainties.summary` 说明。

### Step 1 — 语料索引与定位（必做）
```bash
python3 <skills>/scripts/doc_index.py --work-dir /app/work --input-root /input
python3 <skills>/scripts/doc_index.py --work-dir /app/work --input-root /input --grep "关键词" [--doc D01] [--regex] [--numbers]
```
- 支持 `.pdf`（纯标准库 `pdf_text.py`：Flate/LZW/ASCII85、ToUnicode CMap、逐页 `/Contents`）、`.txt/.md`（`--- page N ---` 分页）、`.csv`（每行拼一条）、`.json`（`paragraphs[]` 内联）、workorder 内联 `paragraphs[]`。
- 每个段落有稳定 `paragraph_id = p<页>-<段序>`（如 `p1-3`）、`kind`（heading/text）、`section`（最近标题）；语料统计写入 `work/corpus.json`（`docs[].paragraphs[]`、`stats.no_text_layer`、`stats.missing_files`）。
- 输出 `work/paragraphs.tsv`（`source_document_id, paragraph_id, page, section, kind, text`）——**抽取时从这里复制原文 quote**，不要凭记忆转述。
- 无文字层 PDF：`no_text_layer=true` + `note`，该文档各字段一律记 `not_reported` 并在 `uncertainties.unverifiable` 登记「PDF 无文字层，未 OCR 不编造」。

### Step 2 — 逐格抽取 `work/papers.json`（模型，2–4 次响应）
对 workorder 的 **每个 field × 每个 document** 写一格（不重不漏）：
```json
{"field_id":"metric_value","source_document_id":"D01","value":"92.5","units":"%",
 "context":"可见光 pH 7、60 min、10 mg/L MB","cell_status":"reported",
 "evidence":{"source_document_id":"D01","paragraph_id":"p1-9",
             "quote":"The composite catalyst removed 92.5 % of methylene blue within 60 min at pH 7."},
 "incomparable_reason":null}
```
- `cell_status` 三选一：`reported`（原文有值）/ `not_reported`（原文未报告，`value` 置空）/ `not_comparable`（有值但口径/条件不符，**保留原值** + `incomparable_reason`）。
- `units` 与 `context` 随值记录：任何含数字的 reported 格必须至少给 `units` 或 `context`（否则 C5 FAIL）。
- `evidence.quote` 连续原文复制（≥6 个归一化字符）；`paragraph_id` 取自 paragraphs.tsv；同一格只绑定一个主要段落。
- 顶层写 `{"documents":[...],"fields":[...],"comparison_dimensions":[...],"cells":[...]}`。
- 只用一次响应写完整 JSON 文件太难时：按文档分批写 `papers_part_*.json` 再用 `python3 -c` 合并，保持格数=docs×fields。

### Step 3 — 抽取核验（必做，0 请求）
```bash
python3 <skills>/scripts/extract_check.py --papers /app/work/papers.json \
  --corpus /app/work/corpus.json --workorder /input/comparison-workorder.json \
  --out /app/work/extract_report.json --annotated /app/work/papers_checked.json
```
- 自动**补齐缺格**为 `not_reported`（记入 `missing_filled`）；逐格回证 quote 是否在标注段落（`paragraph`）/同文档其他处（`document`/`wrong_paragraph`）/别文档/找不到；校验数值格 units|context、not_comparable 原因；未登记的问题写 `errors`。
- 判读：`{"ok": true, ...}` 才进入 Step 4；`ok:false` 时按 `errors_first` 修 `papers.json` 后重跑。`papers_checked.json` 含每格 `verification{verified,quote_scope,...}`。

### Step 4 — 引擎组装 + 模型裁决（约 2–3 次响应）
```bash
python3 <skills>/scripts/compare_engine.py --matrix /app/work/papers_checked.json > /app/work/matrix_raw.json
python3 <skills>/scripts/compare_engine.py --comparable /app/work/papers_checked.json > /app/work/comparable_raw.json
python3 <skills>/scripts/compare_engine.py --conflicts /app/work/papers_checked.json > /app/work/conflicts_raw.json
```
- `matrix_raw.json`：`matrix[]`（36 格 = 3 文档 × 12 字段规模；缺格自动补 not_reported）+ `coverage{cells,reported,not_reported,not_comparable}`。
- `comparable_raw.json`：六维 `verdicts[]`（`full/subset_only/not_comparable/N/A`，含 `classes`、`comparable_docs`、`unreported_docs`、`reason`）、`comparable_dimensions`、`full_dimensions`、`subset_dimensions`、`blocked_dimensions`、`comparable_subset`（全部非阻塞维度同口径的最大文档交集）、`comparable_pairs[]`（每对 `same_dimensions/different_dimensions/missing_dimensions/fully_comparable/can_pool`）、`pooled:false`、`quantitative_pooling_allowed`（仅六维全 full 为 true）。
- `conflicts_raw.json`：`candidates[]`（`direction_conflict_candidate`：方向词 up×down + 双方 `quotes` + `attribution_candidates`（差异字段）+ `candidate_dimensions`；`numeric_difference_candidate`：同一指标数值不同 + 双方 quotes）；**候选只是线索，最终归因由模型按原文裁决**。

然后模型写 `work/adjudication.json`（或直接改 `result.json`），按下列四块补齐：
1. **matrix / comparability**：直接回填引擎产物（`evidence` 保留 quote 与 paragraph_id；`verification.verified` 保留）。
2. **pairwise**：`文档对数 × 维度数` 条，例如 3 文档 × 6 维 = 18 条：
   `{"pair":["D01","D02"],"dimension":"material","verdict":"different","note":"…","evidence":[D01 引文, D02 引文]}`；verdict∈`same|partial|different|not_judged`；**非 not_judged 必须两条来自 pair 双方、逐字回证的引文**；任一方该维度 not_reported 则 `not_judged` + `note`。
   维度→字段建议：task→research_object；metric→evaluation_metric；units→metric_unit；material→material_system；pollutant→target_pollutant；budget→budget。
3. **synthesis**：`consistent[]` 与 `partial[]` 每条 `{statement, evidence[≥2 篇不同文档逐字引文]}`（单篇摘要不算综合）；`conflicts[]` 每条 `{conflict_id, what, docs[≥2 不同文档], attribution_dimension, attribution, quotes[≥2 不同文档逐字引文], resolution}`；`attribution_dimension∈{sample,method,metric,condition,object,scope,unattributable,material,pollutant,budget,task,units,dataset,design,population,instrument,other}`；无法归因填 `unattributable` 并在 `attribution` 写明依据。
4. **claims / uncertainties / coverage**：
   - `claims[]`：`{claim_id, scope:"multi"|"single", statement, evidence[定位引文]}`；`scope=multi`（或含多篇 evidence 文档）必须 ≥2 篇文档证据；
   - `uncertainties{unreported[],unverifiable[],conflicts[],human_review[],summary}`：**每个 not_reported 格与 not_comparable 格都要登记**（条目含 `source_document_id` 与 `field_id`，如 `{"source_document_id":"D02","field_id":"budget","detail":"…"}`）；
   - `coverage` 可由引擎产物复制并按 `pairwise/conflicts/claims` 实际条数同步。
   - `status`：全部交付且校验通过填 `success`；有不可比/未报告格不降级（它们是正常比较结论）；关键材料缺失/仅部分完成填 `partial` 并写 `status_reason`。

### Step 5 — 契约补齐（必做，0 请求）
```bash
python3 <skills>/scripts/compare_engine.py --finalize /app/output/result.json \
  --case /input/case.json --out-dir /app/output
```
- 按 `output_contract` 每个键的语义补全：`comparison_matrix/table`→`result.matrix`；`comparability`→`result.comparability`；`conflict*`→`result.synthesis.conflicts`；`pairwise`→`result.pairwise`；`field*dict/definition`→`field_dictionary`；`synth/integrat*`→`result.synthesis`；`claim*`→`claims`；`uncertain*`→`uncertainties`；`cover/stats`→`coverage`；`verif/check/report/audit`→`{file, judge, issues}`；`*_md/_csv/_file/_path`→产物路径；未识别→`result`。已有非空值不覆盖。`status` 保持模型所填。

### Step 6 — 渲染矩阵（0 请求）
```bash
python3 <skills>/scripts/compare_engine.py --render /app/output/result.json --out-dir /app/output
```
- 写 `comparison_matrix.md`（行=字段+定义，列=每篇文档；每格带 status 与 `paragraph_id@doc`；附可比性 JSON）与 `comparison_matrix.csv`（格级明细，utf-8-sig，行数=格数）。

### Step 7 — 14 项核验（必做）→ 增益双跑（0 请求）→ 复核
```bash
python3 <skills>/scripts/verify_check.py --result /app/output/result.json \
  --workorder /input/comparison-workorder.json --case /input/case.json \
  --corpus /app/work/corpus.json --out-dir /app/output --emit-into
python3 <skills>/scripts/gain_probe.py --result /app/output/result.json \
  --workorder /input/comparison-workorder.json --case /input/case.json \
  --corpus /app/work/corpus.json --out-dir /app/output --emit-into
python3 <skills>/scripts/verify_check.py --result /app/output/result.json \
  --workorder /input/comparison-workorder.json --case /input/case.json \
  --corpus /app/work/corpus.json --out-dir /app/output --emit-into
```
- `check_result.py` 为兼容入口，参数同 `verify_check.py --result … --out /app/output/check_report.json`。
- `verify_check` 打印 `{"verdict":"PASS|FAIL","checks_failed":[...],"problems_first":[...]}`；**FAIL 必须按问题清单修 result.json 后重跑**（不要改校验器、不要绕过）。`verification.md` 与 `verify_check.json` 落盘，`--emit-into` 把核验块写入 `result.verification`（并做 emit 后复算，防自证）。
- `gain_probe` 在真实 result 副本上对比正常（14 项）vs 退化（`--ablate all` 仅保留 C1），并注入 17 类污染（漏格/编造引文/定位错段/数值缺口径/not_comparable 缺原因/not_reported 带值/pairwise 单文档引文/冲突同文档/冲突缺归因/混池/维度 pending/coverage 造假/跨文档 claim 单证据/综合条目单篇引文/未报告未登记/verification 自欺/交付物缺失）+ 3 个边界（干净基线/单检查项消融/复算确定性），写 `result.result.gain_evidence` 与 `gain_evidence.json`；正常应全抓、退化应全漏、边界全 true。

## 14 项检查（verify_check.py）
| 编号 | 名称 | 抓什么 |
|---|---|---|
| C1 | contract_complete | case_id、通用字段、output_contract 全键存在且非空 |
| C2 | status_enum | status 枚举合法；非 success 必有 status_reason |
| C3 | matrix_coverage | workorder 文档×字段全格覆盖；无重复格、未知文档/字段 |
| C4 | evidence_verbatim | reported/not_comparable 每格引文在 corpus 标注段落逐字命中（文档一致、段落一致、≥6 归一化字符；不编造/不改写） |
| C5 | cell_semantics | reported 有值、数值格随 units/context；not_reported 不带值；not_comparable 保留原值+原因 |
| C6 | pairwise_verified | verdict 枚举；非 not_judged 须 pair 双方两条逐字引文；not_judged 有 note |
| C7 | conflicts_attributed | 冲突 quotes≥2 且来自不同文档、逐字命中；有 what、attribution、attribution_dimension 枚举 |
| C8 | claims_verified | 每条 claim 有 statement 与定位引文；多文档 claim ≥2 篇证据；claim_id 不重复 |
| C9 | comparability_gated | 六维 verdict 齐全非 pending、与 classes 自洽；pooled 仅六维全 full 才可为 true；quantitative_pooling_allowed 自洽；子集不跨口径类 |
| C10 | synthesis_multidoc | consistent/partial 每条 ≥2 篇文档逐字引文；unattributable 须写明依据 |
| C11 | unreported_retained | 每个 not_reported / not_comparable 格在 uncertainties 中登记；uncertainties 键齐全 |
| C12 | coverage_counts | coverage 各计数与 matrix/pairwise/conflicts/claims 实数一致；文档/字段集合=workorder |
| C13 | verification_truthful | 已写入的 result.verification 与复算一致（防自欺） |
| C14 | outputs_rendered | comparison_matrix.md/csv 存在、覆盖全文档/全字段/全格；result.json ≤256KB |

`--ablate all` 只保留 C1（退化对照用）；`--ablate C4,C7` 可单独关闭指定检查（调试/归因用）。

## 异常处置
| 异常 | 处置 |
|---|---|
| PDF 无文字层（扫描件/图片） | `doc_index` 标 `no_text_layer=true`；该文档各格 `not_reported`；`uncertainties.unverifiable` 登记；不 OCR 不编造 |
| 语料文件缺失/打不开 | `doc_index` 记 `missing_files`；对应文档格全 not_reported；`uncertainties.unverifiable` 登记；`status=partial` |
| 工单文档无 `file` 字段 | `doc_index` 按 source_document_id/标题/顺序匹配 `/input` 下文件；匹配不到按缺失处理并登记 |
| 工单字段缺失某文档未报告 | 格保留 `not_reported`（`value` 空），`uncertainties.unreported` 登记（C11） |
| 有值但条件/口径不同 | 格保留原值 + `not_comparable` + `incomparable_reason`；可比性维度判 `not_comparable`/`subset_only`；不合并 |
| 冲突无法归因 | 保留双方 quote；`attribution_dimension="unattributable"`、`attribution` 写明为何无法归因；入 `human_review` |
| 仅 1 篇文档 | pairwise 置空；`uncertainties.summary` 说明单文档不构成多文档比较；`status=partial` |
| 语料与工单主题不相关 / 同一论文多版本 | 主题不相关：各格 not_reported 或注明不相关，`status=partial`；多版本：取最新最完整版，旧版差异写 `human_review`，不重复计数 |
| quote 回证失败 / 校验 FAIL | 引文：从 `paragraphs.tsv` 重新逐字复制（不改写），找不到按实际段落降级或改 not_reported；校验：按 `problems_first`/`verification.md` 修 result.json（不手改校验器）重跑 verify 至 PASS |

## 最小调用示例（合成公开示例，非正式评测答案）
输入：`resources/example-workorder.json`（3 文档 D01/D02/D03 光催化去除染料 × 12 字段 × 六维），`examples/example-case.json`（contract 5 键）。
```bash
S=<skills>/scripts; W=/app/work; O=/app/output
python3 $S/build_skeleton.py --case examples/example-case.json --input-root examples --out $O/result.json --work-dir $W
python3 $S/doc_index.py --work-dir $W --input-root examples
# 模型抽取 $W/papers.json（36 格）后：
python3 $S/extract_check.py --papers $W/papers.json --corpus $W/corpus.json \
  --workorder resources/example-workorder.json --out $W/extract_report.json --annotated $W/papers_checked.json
python3 $S/compare_engine.py --matrix $W/papers_checked.json > $W/matrix_raw.json
python3 $S/compare_engine.py --comparable $W/papers_checked.json > $W/comparable_raw.json
python3 $S/compare_engine.py --conflicts $W/papers_checked.json > $W/conflicts_raw.json
# 模型补齐 pairwise/synthesis/claims/uncertainties 后：
python3 $S/compare_engine.py --finalize $O/result.json --case examples/example-case.json --out-dir $O
python3 $S/compare_engine.py --render $O/result.json --out-dir $O
python3 $S/verify_check.py --result $O/result.json --workorder resources/example-workorder.json \
  --case examples/example-case.json --corpus $W/corpus.json --out-dir $O --emit-into
python3 $S/gain_probe.py --result $O/result.json --workorder resources/example-workorder.json \
  --case examples/example-case.json --corpus $W/corpus.json --out-dir $O --emit-into
```
示例输出（完整见 `examples/example-result.json`，**仅示意接口**）：
- 格：`{"field_id":"metric_value","source_document_id":"D01","value":"92.5","units":"%","cell_status":"reported","evidence":{"source_document_id":"D01","paragraph_id":"p1-9","quote":"The composite catalyst removed 92.5 % of methylene blue within 60 min at pH 7."}}`
- 可比性：`metric/units=full`、`pollutant=subset_only (D01/D02=methylene blue)`、`task/material/budget=not_comparable`、`comparable_subset=["D01","D02"]`、`pooled=false`、`quantitative_pooling_allowed=false`
- 冲突：`{"conflict_id":"CF1","docs":["D01","D02"],"attribution_dimension":"material","quotes":[D01 p1-11, D02 p1-3]}`
- 实跑判据：`extract_check ok:true`（36 格 / 34 条 paragraph 引文 / 0 error）；`verify_check PASS 14/14`；`gain_probe normal 14 项 vs degraded 1 项，污染 17/17 抓到、退化漏检 17/17、边界 3/3 true`。

## 资源与限制
- 脚本：`build_skeleton.py`、`doc_index.py`（含 `pdf_text.py`）、`extract_check.py`、`compare_engine.py`、`verify_check.py`、`check_result.py`、`gain_probe.py`（共 8 个）；资源：`resources/field_dictionary.json`、`resources/example-workorder.json`、`resources/result-template.json`、`resources/checklist.md`；示例：`examples/`。
- 仅依赖 Python 3 标准库（无网络/第三方包/符号链接，全 UTF-8）；规模 3–10 篇 × 10–20 字段稳定；pairwise 条数 = C(n,2) × 维度数（10 篇 × 6 维=270 条，预算内），>15 篇按维度分批。
- 六维可比性是「字段口径类」级别的确定性判定（norm_key 去数字/单位/括号后聚类），语义误判风险存在：模型可在 `synthesis` 追加 `partial` 说明或把差异登记 `uncertainties.human_review`，但不得篡改引擎 verdict 掩盖不可比事实。
- 冲突候选来自方向词/数值差词表（召回优先），不替代阅读；每条 conflict 必须给双方逐字引文与归因解释，无法归因写 `unattributable`。PDF 解析为纯标准库轻量实现（无 OCR/版面表格识别）；扫描件或复杂双栏表格如实降级 `not_reported` 并登记，不编造。

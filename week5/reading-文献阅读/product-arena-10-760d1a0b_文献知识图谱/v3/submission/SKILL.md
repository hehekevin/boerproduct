---
name: lit-kg-builder
description: Build an evidence-grounded knowledge graph from scientific papers (multi-paper corpus) with a deterministic, auditable pipeline. The model does the semantic reading (entity mentions/types, relation direction, stance/confidence, verbatim quotes, cross-paper merge decisions, queries); deterministic stdlib scripts do everything mechanical — corpus indexing, contract skeleton, id assignment, CSV/JSON export, graph report, query execution, a 16-point mechanical audit C1-C16 and a gain probe (mechanism ablation + 36 pollution injections). Every node and edge carries source_id, organizer JATS paragraph_id and a verbatim quote re-verified against the source text. Use when asked to extract entities and relations with evidence from papers, align aliases across papers, build nodes/edges knowledge graphs, or answer graph queries that cite the source text. Triggers on /input/case.json, corpus-manifest.json, primary-material.json, secondary-material.json, material.json, or requests mentioning knowledge graph, entity relation extraction, triples, 实体关系抽取, 知识图谱.
---

# 文献知识图谱构建（lit-kg-builder / v3：语义交还模型，机检兜底）

## 强制执行协议（最高优先级）
1. **第 0 步先落骨架**：进入任务先跑 `scripts/kg_skeleton.py`，生成 `work/corpus.json` 与含 `case_id` + `output_contract` 全字段的 `result.json`。此后 `/app/output/result.json` 必须存在且可解析。
2. **语义判断只由模型完成**：谁是实体、是什么类型、关系方向、stance/confidence、逐字引文、跨篇是否合并、问什么查询，全部由你（模型）读 `corpus.json` 原文后写入 `/app/work/kg.json`（+ 可选 `work/queries.json`）。脚本**不猜测语义、不造实体/关系、不用正则打底**；你的抽取质量决定 40 分实际效果，脚本保证不因编号/导出/回证/一致性失分。
3. **证据逐字、定位用组织方段落 ID**：每个实体与每条边必须有 `source_id` + 组织方 JATS `paragraph_id`（材料无 ID 时用骨架分配的 `seg-###`）+ 原文连续短引（≤200 字，建议 ≤60）。**没有证据不许建边**；**禁止自造 PDF 页码**（任何 page/pdf_page/page_number 字段或"page N/第N页"式文本都会被 C6 判错）。
4. **跨篇不融合**：每条边只属于一个 `source_id`，边证据来源必须与两端实体同源；两篇的条件/样本/数值不得合成一条。跨篇同名默认 `not_merged`，必须登记 `merges`（decision=not_merged）与对应 `conflicts`；只有显式同指依据才 `merged` 并给逐字依据。
5. **失败也交付**：所有脚本退出码恒 0，结论看 JSON（`ok` / `validator_verdict` / `problems`）。任何中断仍保留 `result.json`，`status` 设 `partial`/`failed` 并写 `status_reason`。
6. **预算保护**：模型请求靠近 44 次或运行 ≥ 700 秒即停，先跑 `finalize.py` 把已有抽取导出并落盘。

## 输入输出约定
- 输入：`/input/case.json`（`case_id`、`output_contract`、可能内嵌材料）、`task.md`、`corpus-manifest.json`、`primary-material.json`、`secondary-material.json`、`material.json`，以实际存在为准（骨架自适应缺失）。
- 输出（`/app/output/`）：`result.json`（`case_id` + 顶层 `output_contract` 全字段 + `result.{sources,n_paragraphs,entities,triples,merges,conflicts,queries,statistics,outputs,validator,gain_evidence}` + `evidence` + `validator_verdict` + `change_record`）、`nodes.csv`、`edges.csv`、`kg.json`、`kg_report.md`、`queries.json`、`queries.md`。
- 工作区 `/app/work/`：`corpus.json`（来源+段落索引）、`ledger.json`（契约台账）、`kg.json`（你的语义抽取产物）、`queries.json`（可选）、`gain_evidence.json`。运行时只有 `python3`（标准库），无第三方包、无网络。

## 脚本定位（先定位一次，后面复用变量）
```bash
SK=$(dirname "$(find /skills /app -maxdepth 5 -path '*/scripts/kg_skeleton.py' 2>/dev/null | head -1)")
[ -f "$SK/kg_skeleton.py" ] || SK=$(dirname "$(find / -maxdepth 7 -name kg_skeleton.py 2>/dev/null | grep '/scripts/' | head -1)")
echo "SKILL scripts: $SK"
```

## 步骤（S0–S4）

### S0 语料盘点 + 契约骨架（0 请求，必做）
```bash
python3 "$SK/kg_skeleton.py" --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work
```
产出 `/app/work/corpus.json`：`sources[]`（`source_id`/`role`/title/doi/authors/year/license；**根级题录只归第一篇**，第二篇用自己的题录）、`paragraphs[]`（`pid`、`source_id`、`paragraph_id`（组织方 JATS id 或 `seg-###`）、`section`、`text`）。**先读 corpus.json 再抽取**，`paragraph_id` 以它为准（C5/C6 按它回证）。

### S1 模型语义抽取 → 写 `/app/work/kg.json`（唯一的模型步骤）
读 `corpus.json`，按 `references/types.md` 的 10 类实体与 11 个受控谓词（uses/compares/improves/outperforms/achieves/supports/contradicts/part_of/evaluates/derived_from/related_to，或 `rel_*`）抽取，按 `references/triple-spec.md` 定向、`references/normalization.md` 处置跨篇同名。输出 UTF-8 JSON：

```json
{"case_id":"<同 result.json>",
 "entities":[{"entity_id":"P1-E01","mention":"原文表面形式","normalized_name":"规范化名称",
   "type":"method|dataset|material|task|metric|result|disease|gene|researcher|other",
   "aliases":[],"source_id":"P1","evidence":[{"paragraph_id":"p3","quote":"原文逐字短引"}],
   "attribution":"self_reported|cited_other|unclear","note":""}],
 "triples":[{"triple_id":"P1-T001",
   "subject":{"entity_id":"P1-E01"},"predicate":"uses","object":{"entity_id":"P1-E02"},
   "condition":"原文限定条件，无则空串","stance":"affirmed|negated|conditional|speculative",
   "confidence":"high|medium|low",
   "evidence":{"source_id":"P1","paragraph_id":"p12","quote":"原文逐字短引"},
   "attribution":"self_reported","note":""}],
 "merges":[{"canonical_id":"M01","normalized_name":"跨篇同名","members":["P1-E01","P2-E01"],
   "decision":"merged|not_merged","basis":"依据（规则或原文短引）",
   "evidence":[{"source_id":"P2","paragraph_id":"p4","quote":"仅 merged 时必填逐字依据"}]}],
 "conflicts":[{"conflict_id":"CF01","name":"跨篇同名","type":"same_name_different_instance|cross_paper_result_conflict",
   "sources":["P1","P2"],"basis":"为何不合并/为何矛盾",
   "evidence":{"source_id":"P1","paragraph_id":"p2","quote":"短引"}}],
 "queries":[{"query_id":"Q1","type":"neighbor|predicate|cross_paper|negation|conflict|entity_lookup",
   "target":"实体ID或名称","predicate":"","question":"自然语言问题"}]}
```
- 实体数建议 8–30、边 8–30：覆盖摘要/方法/结果/结论的关键方法、数据集、材料、指标与定量结果；同段多关系分别建边。`mention` 必须原样出现在其证据段落中（C9）；`quote` 必须逐字连续（可含一处 `[...]` 省略）；`entity_id`/`triple_id` 可省略由脚本按 `<source_id>-E##`/`-T###` 补。
- 方向：主语侧实体→宾语侧实体；否定句用 `stance=negated` 不反向；比较句优者→劣者；`related_to` 兜底必须在 `note` 写理由。查询可省略（脚本按图确定性补足 ≥3 个并标 `auto_generated`）；自己写时 ≥3 个、覆盖不同 `type`。
- 写入后自查：`python3 -c "import json;d=json.load(open('/app/work/kg.json'));print(len(d['entities']),len(d['triples']))"`；解析失败必须整体重写该文件（不要 sed 局部改 JSON）。

### S2 导出 + 查询 + 复核 + 增益探针（0 请求，一条命令）
```bash
python3 "$SK/finalize.py" --work /app/work --out-dir /app/output --result /app/output/result.json
```
它依次执行：`kg_export.py`（编号补全、三元组主语/宾语解析为 entity_id、写 `nodes.csv`/`edges.csv`/`kg.json`/`kg_report.md`、回填 result 与契约字段）→ `kg_query.py`（真实执行查询并写 `queries.json`/`queries.md`）→ `kg_audit.py --emit-into --quiet`（C1–C16）→ `gain_probe.py --emit-into`（增益证据）。也可单独运行：
```bash
python3 "$SK/kg_export.py" --work /app/work --out-dir /app/output --result /app/output/result.json
python3 "$SK/kg_query.py"  --work /app/work --out-dir /app/output --result /app/output/result.json
python3 "$SK/kg_audit.py"  --result /app/output/result.json --work-dir /app/work --out-dir /app/output --emit-into
python3 "$SK/gain_probe.py" --result /app/output/result.json --work-dir /app/work --emit-into
```

### S3 按 problems 修复（最多 3 轮）
看 `finalize` 打印的 `validator_verdict` 与 `problems`（形如 `C5:quote_not_verbatim@P1-T001`）。常见修法：
- `C5:quote_not_verbatim_*` / `quote_not_at_locator_*`：打开 `corpus.json` 找到该 `paragraph_id` 的 `text`，**原样复制**连续片段替换 quote，或把 `paragraph_id` 改成实际所在段落。
- `C6:page_claim_*` / `C6:paragraph_not_found_*`：删掉任何 page 字段与"page N/第N页"文字；`paragraph_id` 用 `corpus.json` 里存在的 ID。
- `C7:cross_source_endpoint_*` / `fused_multi_source_*`：边与两端实体必须同一 `source_id`；一条边不得挂多个 source_id；把跨篇的两条边分开写。
- `C8:cross_paper_name_unregistered_*`：跨 ≥2 篇同名的 `normalized_name` 必须登记 `merges`（`not_merged` 还需对应 `conflicts`）；`merged` 必须有逐字依据 evidence；`merge_without_basis_*` 补 `basis`。
- `C9:mention_not_in_evidence_paragraph_*`：`mention` 改为证据段落里原样出现的写法。
- `C10:predicate_uncontrolled_*`：改用受控谓词或 `rel_*`；`related_to_without_justification_*` 在 `note` 写理由。
- `C12:query_count_mismatch_*` / `query_not_executed_*`：重跑 `kg_query.py`（脚本重算计数）；未知查询类型改合法 `type`。
- `C13:*`（CSV/报告缺失、`kg_json_counts_mismatch`、`outputs_counts_mismatch`）：重跑 `finalize.py` 重导出。
- `C15:status_overclaim`：修正问题，或把 `status` 改 `partial` 并在 `limitations` 列出问题编号。
修改 `kg.json`（或 `queries.json`）后**重跑 S2**，直到 `PASS`（`problems` 为空）。3 轮后仍不 PASS：保留诚实部分，`status=partial`，`limitations` 写明未通过的检查编号。

### S4 收尾自检（0 请求）
```bash
python3 -c "import json;r=json.load(open('/app/output/result.json'));print(r['validator_verdict'], r['result']['statistics'], r['status'])"
python3 "$SK/kg_audit.py" --result /app/output/result.json --work-dir /app/work --out-dir /app/output
```
确认：`result.json` 含 `case_id` + `output_contract` 全字段；`validator_verdict=PASS`；`nodes.csv`/`edges.csv`/`kg.json`/`kg_report.md`/`queries.md` 存在且计数一致；`status` 如实（`success`/`partial`/`failed`）。

## 校验器抓的 16 类问题（kg_audit.py）
| 编号 | 检查内容 |
|---|---|
| C1 | 契约字段齐全 + case_id 有效 + 语料有来源 |
| C2 | 实体与三元组非空（failed/refused/input_error 除外） |
| C3 | 实体必备字段、type 在体系内（other 需 note）、evidence 非空且含 paragraph_id+quote、短引 ≤200 字 |
| C4 | 三元组必备字段、subject/object 为已登记实体（禁幽灵实体）、direction=subject_to_object、stance/confidence/attribution 枚举 |
| C5 | 证据逐字回证（实体与边的 quote 出现在所引来源段落；支持 `[...]` 省略；报 `quote_not_at_locator` / `quote_not_verbatim`） |
| C6 | 定位合规：paragraph_id 存在于该来源段落；禁止 PDF 页码字段与"page N/第N页"式自造页码 |
| C7 | 跨篇不融合：边证据 source_id = 两端实体 source_id；禁一条边挂多来源；实体证据来源与实体一致 |
| C8 | 跨篇同名必须登记 merges 或 conflicts；merge 成员≥2/decision 合法/basis 非空/merged 需逐字证据/not_merged 需对应 conflict；conflict 需 basis+sources |
| C9 | mention 必须出现在其所引证据段落原文中 |
| C10 | 谓词受控（11 谓词 / contract relation_types / rel_*）；related_to 需 note 理由 |
| C11 | entity_id 唯一、triple_id 唯一；source_id 必须存在于 corpus 来源表 |
| C12 | 查询 ≥3、executed=true、类型合法、有 result.count/evidence/unresolved；计数与在图上重算一致 |
| C13 | nodes.csv/edges.csv 行数=实体/三元组数、kg.json 与 result 计数一致、kg_report.md 含全部 id、outputs 计数一致 |
| C14 | result.evidence 条数 = 实体证据数 + 边证据数，且每条含 source_id/paragraph_id/quote |
| C15 | uncertainties/unreported/limitations 为列表；result.conflicts 与 result.result.conflicts 一致；status=success 时不得残留 problem（status_overclaim） |
| C16 | statistics 11 项（n_entities/n_triples/n_merges/n_conflicts/n_merged/n_not_merged/n_queries/n_sources/n_paragraphs/entities_by_type/triples_by_predicate）逐一相等 |

## 异常处置
| 场景 | 处置 |
|---|---|
| 材料缺失/不可读/无文本层 | 不 OCR、不编造；`status=partial|failed`，原因写 `status_reason` 与 `limitations` |
| case.json 缺失或不合法 | kg_skeleton 仍写骨架（case_id=unknown）；`status=failed`，说明原因 |
| 实体类型超出体系 | `type=other` 且 `note` 写真实类别 |
| 否定句/比较句/推测句 | 按原文 `stance`/方向，拿不准 `confidence=low` |
| 跨篇同名 | 默认 `not_merged` + 登记 conflict；仅显式同指依据才 `merged` |
| 转述他人工作 | `attribution=cited_other`，`confidence` ≤ medium |
| 查询无结果 | 如实返回空列表并在 `unresolved`/`note` 说明检索范围 |
| 原文缺失/图表数据 | 不推断；进 `unreported`，`limitations` 写线性化与无页码说明 |
| 预算耗尽 | 先跑 `finalize.py` 落盘已完成部分，`status=partial` |

## 增益证据（finalize 自动写入 `result.gain_evidence`）
- **机制消融**：同一 result.json 跑正常（C1–C16 全开）与 `--ablate all` 两模式，问题数之差即校验层实际抓到的缺陷数。
- **污染注入自测**：内置合成双论文基线（9 实体/5 边/3 合并/3 冲突/4 查询），注入 **36 类**典型错误（丢 case_id/契约字段、空实体/空三元组、缺引文/缺定位/假引文/引错段、非法类型、自造页码、mention 不在段落、方向反了、幽灵实体、失控谓词、非法 stance、跨源端点、多源融合、重复 id、未知来源、跨篇同名未登记、merge 无依据、merged 无证据、not_merged 未登记冲突、查询<3/未执行/计数不符、CSV 缺失、报告缺失、统计不一致、证据绑定不符、冲突登记不符、过度声明），正常模式 **36/36** 命中、退化模式 **0/36** 命中；干净基线必须 PASS、两次运行一致、空输入须诚实 FAIL 且不崩溃。
- **诚实边界**：这是校验层开/关的机制消融与污染反例对照，**不等于**平台「基础 Agent vs 参赛 Skill」白板对照；平台对照由平台生成。examples 与探针基线均为虚构合成示意，不是任何正式案例结果。

## 资源索引
- `references/types.md`：10 类实体 + 11 谓词方向规则（唯一事实源）
- `references/triple-spec.md`：三元组/实体 schema、证据定位强制回填、建边禁忌、CSV 格式
- `references/normalization.md`：篇内合并、跨篇合并门槛、合并/冲突记录 schema
- `references/checklist.md`：交付前自检清单（A 实体 / B 关系 / C 跨篇 / D 查询输出 / E 定位合规）
- `resources/result-template.json`、`resources/fields-dictionary.md`
- `examples/example-case.json`、`examples/example-input/*`、`examples/example-kg.json`：虚构教学样例（催化剂 QX，非正式结果），可作 S1 输出格式模板
- `scripts/`：`kg_skeleton.py`、`kg_export.py`、`kg_query.py`、`kg_audit.py`、`gain_probe.py`、`finalize.py`（均纯标准库、退出码恒 0）

## 已知限制
- 不做 OCR、不解析二进制 PDF（依赖平台文本导出）；原文缺失内容一律进 `unreported`。
- 别名归一只做字面归一（大小写/连字符/缩写），不做本体映射；跨篇同指只按显式依据合并。
- 定位只用组织方段落 ID 或 `seg-###`，不含 PDF 页码；正文行内公式/上下标按输入文本的线性化形式保留。
- 脚本的确定性检查只覆盖可机械判定的 16 类问题，不评价抽取的科学价值；该部分由模型判断并在 `note` 说明。

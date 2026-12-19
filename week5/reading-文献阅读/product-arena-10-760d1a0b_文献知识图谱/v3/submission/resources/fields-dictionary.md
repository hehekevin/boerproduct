# 字段字典（lit-kg-builder v3）

> 供模型写 `/app/work/kg.json` 与排查 `kg_audit.py` problems 时查阅。取值域即机检枚举，写错会被 C3/C4/C10 抓。

## 1. 实体（entities[]，写 kg.json）

| 字段 | 必填 | 取值域 / 规则 | 机检 |
|---|---|---|---|
| entity_id | 可省（脚本补 `<source_id>-E##`） | 全局唯一，建议 `P1-E01` | C3 / C11 |
| mention | 是 | 原文表面形式，必须原样出现在其证据段落 | C9 |
| normalized_name | 是 | 规范化名称（不翻译、不改官方符号大小写） | C3 |
| type | 是 | method / dataset / material / task / metric / result / disease / gene / researcher / other；other 必须在 note 写真实类别 | C3 |
| aliases | 否 | 篇内其他写法（缩写定义、大小写/连字符变体） | — |
| source_id | 是 | 必须存在于 corpus.json 的 sources | C11 |
| evidence | 是 | `[{paragraph_id, quote}]` 非空；quote 逐字连续、≤200 字（建议 ≤60）、可含一处 `[...]` 省略；paragraph_id 必须存在于该来源段落 | C3 / C5 / C6 |
| attribution | 是 | self_reported / cited_other / unclear | C4 |
| note | 否 | 存疑说明、other 类别、篇内同名区分依据 | — |

## 2. 三元组（triples[]，写 kg.json）

| 字段 | 必填 | 取值域 / 规则 | 机检 |
|---|---|---|---|
| triple_id | 可省（脚本补 `<source_id>-T###`） | 全局唯一 | C4 / C11 |
| subject / object | 是 | `{entity_id}` 或 `{name}`；必须是已登记实体（禁幽灵实体）；两端实体与边必须同一 source_id | C4 / C7 |
| predicate | 是 | uses / compares / improves / outperforms / achieves / supports / contradicts / part_of / evaluates / derived_from / related_to（或 contract relation_types、`rel_*`）；related_to 需 note 理由 | C10 |
| direction | 脚本默认 | 固定 `subject_to_object` | C4 |
| condition | 是（可为空串） | 原文限定条件（温度/数据集/样本量），不得凭空加 | — |
| stance | 是 | affirmed / negated / conditional / speculative | C4 |
| confidence | 是 | high / medium / low（转述最高 medium） | C4 |
| evidence | 是 | `{source_id, paragraph_id, quote}` 或数组（按重要性排序）；逐字回证，禁 PDF 页码 | C5 / C6 / C7 |
| attribution | 是 | self_reported / cited_other / unclear | C4 |
| note | 否 | 推断理由、存疑说明 | — |

## 3. 合并与冲突（merges[] / conflicts[]，写 kg.json）

| 对象.字段 | 必填 | 取值域 / 规则 | 机检 |
|---|---|---|---|
| merge.canonical_id | 可省（脚本补 M##） | 唯一 | — |
| merge.normalized_name | 是 | 跨篇同名（与实体 normalized_name 一致） | C8 |
| merge.members | 是 | ≥2 个 entity_id，来自 ≥2 个 source_id | C8 |
| merge.decision | 是 | merged / not_merged | C8 |
| merge.basis | 是 | 非空：规则编号（rule-1/rule-2）或原文短引理由 | C8 |
| merge.evidence | merged 时必填 | `[{source_id, paragraph_id, quote}]` 逐字依据；not_merged 可省 | C8 |
| conflict.conflict_id | 可省（脚本补 CF##） | 唯一 | — |
| conflict.name | 是 | 同名/冲突对象名称 | C8 |
| conflict.type | 是 | same_name_different_instance / cross_paper_result_conflict | — |
| conflict.sources | 是 | 涉及来源列表（≥2） | C8 |
| conflict.basis | 是 | 为何不合并 / 为何矛盾 | C8 |
| conflict.evidence | 建议 | `{source_id, paragraph_id, quote}` | — |

**规则**：跨 ≥2 篇来源的同名 normalized_name 必须登记 merges 或 conflicts（C8 `cross_paper_name_unregistered_*`）；`not_merged` 必须与该名称的 conflicts 对应（C8 `not_merged_unregistered_conflict_*`）。

## 4. 查询（queries[]，写 work/queries.json 或 kg.json）

| 字段 | 必填 | 取值域 / 规则 | 机检 |
|---|---|---|---|
| query_id | 可省（脚本补 Q1..） | 唯一 | C12 |
| type | 是 | neighbor / predicate / cross_paper / negation / conflict / entity_lookup | C12 |
| target | neighbor/cross_paper/entity_lookup 用 | 实体 ID 或 normalized_name | C12 |
| predicate | predicate 用 | 受控谓词 | C12 |
| question | 建议 | 自然语言问题 | — |

脚本执行后回填：`executed`、`result{count,nodes,edges,items}`、`evidence[]`、`unresolved[]`、`note`。C12 按图上重算 `count`（predicate/negation/cross_paper/neighbor/conflict）。未写或 <3 个时脚本按图确定性补足并标 `auto_generated`。

## 5. result.json 顶层与 result 内层

| 位置 | 字段 | 说明 | 机检 |
|---|---|---|---|
| 顶层 | case_id | 来自 case.json；缺失 unknown | C1 |
| 顶层 | status / status_reason | success / partial / failed；success 时不得残留 problem | C15 |
| 顶层 | contract_fields | 骨架记录的 output_contract 键列表 | C1 |
| 顶层 | 契约字段（entities/triples/merges/conflicts/queries/status…） | kg_export 按字段名语义回填 | C1 |
| 顶层 | evidence | 节点证据 + 边证据的扁平绑定，条数相等且每条三要素齐全 | C14 |
| 顶层 | uncertainties / unreported / limitations | 列表（或字典） | C15 |
| 顶层 | conflicts | 与 result.result.conflicts 一致 | C15 |
| 顶层 | validator_verdict | PASS / FAIL | — |
| 顶层 | change_record | 各步 S0/S2/S3/S4/S5 记录 | — |
| result | sources / n_paragraphs | 来自 corpus.json | C1 / C16 |
| result | statistics | 11 项，逐一与实体/边/合并/冲突/查询/来源/段落相等 | C16 |
| result | outputs | nodes.csv/edges.csv/kg.json/kg_report.md/queries.json/queries.md + 计数 | C13 |
| result | validator | `{verdict, problems, checks_run, counts}` | — |
| result | gain_evidence | 机制消融 + 36 类污染 + 3 边界 + 诚实边界 | — |

## 6. 导出物

| 文件 | 内容 | 机检 |
|---|---|---|
| nodes.csv | `entity_id,normalized_name,type,source_id,aliases,attribution,evidence_paragraph_ids,note`，行数=实体数 | C13 |
| edges.csv | `triple_id,subject_id,subject_name,predicate,object_id,object_name,direction,condition,stance,confidence,source_id,paragraph_id,quote,attribution,note`，行数=三元组数 | C13 |
| kg.json | 归一后的完整图（entities/triples/merges/conflicts/statistics） | C13 |
| kg_report.md | 来源表、统计、节点表、边表、合并/冲突表，含全部 id | C13 |
| queries.json / queries.md | 已执行查询、结果计数、证据、未决项 | C12 |

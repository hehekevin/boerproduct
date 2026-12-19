# 字段字典 — 断言对象（`/app/work/assertions.json` → `result.json`）

| 字段 | 必填 | 取值域 / 形态 | 说明 | 机检 |
|---|---|---|---|---|
| `id` | 是 | `NP001`… 唯一 | 断言标识；同时用于 nanopub URI 尾段、TriG id、对照表行 | C3, C11 |
| `statement` | 是 | 单句文本 | 单一、可判断真假的断言；保留限定与原文强度；不得塞多句/分号并列 | C3, C7, C8 |
| `subject` | 是 | 文本 | 断言主体（化合物/基因/方法/样本） | C3 |
| `predicate` | 是 | `npex:` + 受控词 | `increases|decreases|associatedWith|causes|treats|expresses|locatedIn|measuredAs|reportsMethod|inhibits|promotes` 或 `npex:rel_<自定义>` | C3, C7, C9 |
| `object` | 是 | 文本 | 断言客体（效应/终点/对象） | C3 |
| `qualifiers` | 否 | 文本数组 | 条件/范围/时间点/剂量/模型（不进入主三元组） | — |
| `kinds` | 否 | `numeric` / `causal` / `comparison` / `mechanistic` … | 断言类型标签 | — |
| `falsifiable` | 否 | bool | 是否可被实验/数据证伪 | — |
| `assertion_strength` | 是 | `definitive` / `suggestive` / `conditional` / `correlational` | 保守取原文最低强度 | C3, C7 |
| `hedging_markers` | 是 | 非空数组；无则为 `["none"]` | 原文 hedging 词（`may`,`suggest`,`associated with`,`likely`…） | C3, C7 |
| `numeric_items` | 否 | 文本数组 | 原文数值/单位/区间/p 值（逐字保留） | — |
| `evidence_quote` | 是* | ≤300 字原文片段 | 必须能在所引来源段落逐字命中；可含一处 `[...]` 省略；长度 >400 报 `quote_too_long` | C3, C5 |
| `evidence_location` | 是* | 对象 `{page,page_basis,section,paragraph,sentence,figure}` | `paragraph` = `source.json` 中该段落的 1 起始序号或 `paragraph_id`；有 `page` 必须有 `page_basis` | C3, C6 |
| `evidence_type` | 是 | `direct` / `inferred` | `inferred` 必须写 `inference_note` | C3, C10 |
| `inference_note` | 条件 | 文本 | 间接推论链（跨图表/跨段推理） | C10 |
| `confidence_basis` | 条件 | 文本 | supported/partial 必填：为何判该强度与证据 | C10 |
| `support` | 是 | `supported` / `partial` / `unsupported` | unsupported 不导出 nanopub，必须写 `drop_reason` | C3, C4, C15 |
| `source_id` | 是 | `source.json` 中 `papers[].source_id` | 每条断言只绑定直接支撑它的来源 | C3, C11 |
| `verification` | 否 | `pass` / `degraded` / `dropped` / 空 | `dropped` 必须写 `drop_reason` 且不导出 | C4 |
| `drop_reason` | 条件 | 文本 | unsupported 或 dropped 的原因 | C4 |

\* `support=unsupported` 时可留空（C3 放行）。

## 来源段落对象（`source.json`）
| 字段 | 说明 |
|---|---|
| `pid` | 全局唯一段落标识（`S<source_id>-P<序号>`） |
| `source_id` | 来源（论文/材料）标识，`S1`、`S2`… |
| `paragraph_id` | 该来源内段落序号或原文 JATS/XML 的 `paragraph_id` |
| `page` / `section` | 有则填，无则空串 |
| `text` | 段落原文（逐字回证的唯一依据） |

## 顶层与结果字段
| 位置 | 字段 | 说明 |
|---|---|---|
| 顶层 | `case_id` | 与输入一致（缺失为 `unknown`） |
| 顶层 | `output_contract` 各字段 | 输入声明的键（如 `assertions`,`evidence`,`nanopublications`,`uncertainties`,`status`）必须存在 |
| 顶层 | `uncertainties[]` | 不可导出/矛盾/模糊项，至少含 `assertion_id`、`reason` |
| 顶层 | `validator_verdict` / `result.validator` | `PASS`/`FAIL` + `problems[]` + `checks_run[]` |
| `result` | `assertions[]` | 由 `np_export.py` 从 `work/assertions.json` 回填 |
| `result` | `statistics` | `candidates_extracted / n_supported / n_partial / n_unsupported / nanopub_count / n_exported` |
| `result` | `outputs` | `trig_file / comparison_table / nanopub_count / table_entries` |
| `result` | `nanopublications[]` | 每条导出 nanopub 的 URI 与三命名图 |
| `result` | `gain_evidence` | 机制消融 + 污染注入 + 边界 + 诚实边界声明 |

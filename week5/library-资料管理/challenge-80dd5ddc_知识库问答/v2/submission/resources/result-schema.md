# library-qa 产物结构、规则与机检（参考手册）

本文件是 `SKILL.md` 的配套参考：字段结构、检索与弃答规则、阈值、缺口类型、契约字段映射与 16 项独立机检明细。所有规则与 `scripts/*.py` 的实现一一对应。

## 1. 产物清单

| 文件 | 产生步骤 | 说明 |
|-|-|-|
| `/app/output/result.json` | 全流程 | 顶层契约字段 + `result` 明细 + `claims / uncertainties / changelog` |
| `/app/work/scan.json` | scan.py | 只读盘点：files（doc_id/rel_path/sha256/size/format/text_status/text/meta/aliases/flags）、controls（requests/categories/naming_template/tag_vocabulary） |
| `/app/output/raw_snapshot.json` | scan.py | 输入快照（rel_path/sha256/size/format/text_status），用于证明全流程未改动输入 |
| `/app/work/classify.json` | classify.py | 类型/主题/标签/规范名（doc_type、topic、tags、new_name、target_rel、evidence） |
| `/app/work/versions.json` | versions.py | 版本组 groups[]、doc_role{doc_id:{group_id,role,keep,version_label}} |
| `/app/work/kb.json` | qa.py | 段落级知识库（docs/units/unreadable/df_size/sha256） |
| `/app/output/kb_index.json` | qa.py | 知识库索引视图（docs 摘要 + units_digest + 指纹） |
| `/app/output/answers.json` | qa.py | 逐请求回答（= result.answers） |
| `/app/output/report.md` | qa.py | 6 节中文问答报告（含“统计：”行） |
| `/app/output/verify.json` | verify.py | 16 项独立机检结果 |

## 2. 段落级知识库（kb.json）

- `tokenizer`：`en-word(lower,light-plural)+zh-bigram`；`k1=1.4`，`b=0.6`，`max_chars_per_unit=700`。
- `docs.<doc_id>`：`doc_id, rel_path, name, sha256, size, format, text_status, readable, encoding, title, authors, year, doi, journal, keywords, aliases, doc_type, topic, tags, role, version_label, group_id, keep_doc_id, n_units, n_chars`。
- `units[]`：`unit_id(U0001…), doc_id, seq, para_no, char_start, char_end, line_start, line_end, text, n_chars`。
  - 切分：空行切段 → 超过 700 字符的段落按句（`。！？!?；;`、`. `、换行）合并切分 → 去首尾空白 → 长度 < 8 字符丢弃。
  - `char_start/char_end` 是**源文件全文**的字符偏移（闭开区间），`text == 源文[char_start:char_end]`；`line_start/line_end` 由全文换行计数得出（1 起）。
- `unreadable[]`：`doc_id, rel_path, format, text_status, reason, sha256, flags`。
- `df_size`：词项文档频率数；`sha256` 指纹 = 逐单元 `"unit_id|doc_id|char_start|char_end|" + sha256(text) + "\n"` 流式 sha256。
- `kb_index.json` 与 `kb.json` 同指纹，`units_digest` 为单元坐标摘要（不含正文）。

## 3. 检索与作答规则

### 3.1 词项

- 英文：`[a-z0-9]` 小写词（Len ≤ 1 丢弃；停用词丢弃；长度 > 3 且以 s 结尾追加去复数形）。
- 中文：按 `STOP_ZH_CHARS` 停用字切成片段，长度 ≥ 2 的片段取 bigram，单字片段保留（非停用字）。
- 问题侧额外过滤 `QSTOP_EN`（list/find/document/paper/report/describe/discuss…）与 `QSTOP_ZH_BG`（什么/哪些/如何/多少/请/列出/总结/论文/报告…）。
- 未登录词（不在 `idf` 中）权重 `log(n_units+1)+0.5`，参与覆盖率分母——问题里出现库中完全没有的实词会显著拉低覆盖率，从而触发弃答。

### 3.2 打分

- BM25：`idf(t)=ln((n-df+0.5)/(df+0.5)+1)`，`score(u)=Σ w_t · f(t,u)(k1+1)/(f+k1(1-b+b·|u|/avgdl))`。
- 元数据加权：问题词命中题名/别名/关键词/标签/主题/期刊（出现次数封顶 2）且不在单元正文时，加 `0.35·w_t·cnt`。
- 覆盖率：`wcov` = 命中词权重和 / 问题实词权重和（命中含元数据命中）。
- 排序：`(-score, -wcov, role_rank, doc_id, unit_id)`，`role_rank: keep=0 < superseded_version=1 < exact_duplicate=2`。
- 过滤：请求顶层或 `filters` 子对象支持 `year/years/author/type/doc_type/tag/topic/role/format/doc_id/doc_ids`。

### 3.3 阈值与状态

| 参数 | 默认 | 含义 |
|-|-|-|
| `min_wcov` | 0.55 | 非列表题最佳单元作答门槛，也是弃答判定线 |
| `min_wcov_list` | 0.60 | 列表题文档级覆盖门槛（不足时退取 doc_wcov ≥ 0.45 的前 3 份） |
| `min_wcov_second` | 0.50 | 第 2 条起佐证/对照引文的最低覆盖，防弱相关混入造成假冲突 |
| `oov 且仅 1 个命中实词` | need=0.90 | 防止单一泛词撑起回答 |

| status | 触发 | 引文 | 缺口 |
|-|-|-|-|
| `answered` | 覆盖达门槛 | ≥1 条逐字引文 | 可选 `unreadable_source` |
| `conflict` | 数值型问题且 ≥2 条引文数值集合不同 | 并列 ≥2 条 | `conflict` |
| `insufficient_evidence` | 无实词 / 空问题 / 最佳覆盖不足 | 0 条 | `no_query_terms` / `empty_question` / `no_evidence`（+ `unreadable_source`） |

- `list` 列表题：文档级覆盖筛选 → 版本组去重（若命中非 keep 成员且保留件覆盖 ≥ 0.60 则替换为保留件）→ 前 8 份各取最高分单元 1 条 claim；同组其他版本写入 `also_in`。
- 非列表题：候选单元取每组最高分（keep 优先），最多 3 条（`compare` 4 条）；次要引文须 `wcov ≥ 0.50`。
- 引文选择：单元内按句切分，取命中权重和最大的一句；`quote` 为原文逐字子串，`char_start/char_end` 由单元起点 + 句偏移计算，`line_start/line_end` 由全文换行计数计算。
- 引用非 keep 版本：`notes` 写明保留件 `keep_doc_id` 与版本标签，置信度不得为 `high`。
- `index` / `recovery` 请求不检索：由 `kb.json` 与 `versions.json` 实时统计生成 `evidence_stats`（只读声明 + 不可读清单）。

### 3.4 题型识别（detect_qtype）

`list`（which documents / list all / 哪些文件 / 列出 / 有哪些…）→ `yesno`（句首 is/are/does/do… 或 是否/吗）→ `numeric`（how many / how much / what year / 多少 / 几 / 比例…）→ `compare`（compare / difference / vs / 区别 / 对比）→ `factoid`。

### 3.5 claim 结构

```json
{"claim_id":"C001","answer_id":"Q02","text":"…≤300字…","quote":"逐字引文",
 "doc_id":"D01","title":"…","source_rel":"downloads/…md","sha256":"…",
 "doc_type":"journal-article","year":2022,"version_label":"published","role":"keep",
 "group_id":"G01","keep_doc_id":"D01",
 "locator":{"unit_id":"U0009","para_no":4,"line_start":14,"line_end":14,"char_start":547,"char_end":664},
 "score":14.09,"wcov":0.882,"matched_terms":["benchmark","casp14","model"]}
```

## 4. 版本组与保留件

- 归组依据：`sha256`（同内容）、`doi`（排除 erratum/supplement）、`title-author-year`（标题/别名归一化 key 长度 ≥ 8，第一作者姓一致或缺失，年份 ±1）、`alias`（别名指向组内他人标题）。
- 打分：阶段词（published 4.0 > camera-ready 3.8 > conference 3.5 > accepted 3.2 > revised 2.6 > preprint 1.5 > draft 1.0；无阶段词按类型给基础分 journal-article 4.0 / conference 3.5 / thesis 3.0 / 其余 0.5）+ 管理员注记（保留类 +3，作废类 −3）+ 版本号 0.3×n（上限 1.5）+ 元数据完整度（doi/journal/authors 各 +0.15）+ 文件名像副本（`(1)`/副本/copy）−0.5。
- 角色：`keep`（每组恰 1 份）、`exact_duplicate`（同 sha256）、`superseded_version`（同作品其他版本）。

## 5. 契约字段映射（qa_fill）

先按字段名精确映射（`answers/search_answers→answers`、`citations→citations`、`evidence→evidence`、`gaps→gaps`、`confidence_summary→confidence_summary`、`search_scope→search_scope`、`retrieval→retrieval`、`knowledge_base→knowledge_base`、`inventory→inventory`、`manifest→manifest`、`version_groups→version_groups`、`operations→operations`、`failures→failures`、`report→report`、`sources_snapshot→sources_snapshot`、`classification/tags/naming/organization→同键`），未命中再按名称/说明关键词（缺口→证据→引用→回答→置信→范围→检索→知识库→来源），最后回退 `common.map_contract` 与 `result.summary`。映射结果记在 `result.contract_fill`。

## 6. 独立机检（verify.py，V01–V16）

| 编号 | 检查 | 判据 |
|-|-|-|
| V01 | 契约字段齐全非空 | `output_contract.fields` 全部非 null 且非空；`case_id` 与 case.json 一致 |
| V02 | 状态与结构完整 | `status ∈ {complete, partial}`；`result` 必备键齐全；`answers.json == result.answers` |
| V03 | 输入文件守恒 | 独立重遍历 `/input`（排除控制文件）逐文件 sha256/size 与 manifest 一一对应，不多不少 |
| V04 | 知识库索引指纹一致 | 重算 kb.sha256；kb_index 与 kb 的 n_docs/n_units/n_docs_readable/sha256 相等；n_docs_readable 等于 0 单元外文档数 |
| V05 | 引文逐字性与来源 sha256 | `quote` 是源文件文本子串；`源文[char_start:char_end] == quote`；claim.sha256 == 磁盘文件 sha256 |
| V06 | 定位坐标 | `unit_id` 存在且属于该 doc；`para_no` 一致；quote 在单元内；区间不越界；`line_start/line_end` 由全文重算一致 |
| V07 | 引文—回答—引用清单一致 | 每个 claim 归属的 answer 的 claims/citations 均含它；citations 与 claim 字段一致；matched_terms 都出现在引文里 |
| V08 | 请求覆盖与状态合法 | answers 数/顺序与请求一致；status 合法；answered/conflict 有引文（index/recovery 有 evidence_stats）；insufficient 无引文 |
| V09 | 弃答诚实性与作答门槛 | insufficient 必须有 no_evidence/empty_question/no_query_terms 且置信 low；answered/conflict 最高 wcov ≥ min_wcov（列表题 ≥ 0.45），次要引文 ≥ min_wcov_second |
| V10 | 数值冲突检测 | numeric 题多来源数值集合不同必须 `conflict`；`conflict` 必须有 conflict 缺口、≥2 条引文且数值确有差异 |
| V11 | 版本与去重处置 | 每组成员与 keep 自洽；claim 的 role/version_label/group_id/keep_doc_id/title/source_rel/sha256/doc_type/year 等于 manifest；引用非 keep 必须注明保留件且不得置信 high；列表题同组不重复 |
| V12 | 检索命中真实 | hit 单元存在且 doc_id 一致；wcov ∈ [0,1]；score 数值；matched ⊆ 查询 tokens；有结论时 n_hits ≥ 1 |
| V13 | 报告计数与引文落盘 | 报告“统计：”行数字等于实际计数；含每个 `### QID`、`[Cxxx]` 与逐字引文；result.report 计数与长度一致 |
| V14 | 元数据绑定与只读快照 | raw_snapshot 文件集合与 sha 等于当前磁盘；kb.docs 与 manifest 元数据一致；operations ≥ 5 条且 mode 仅 read-only/write-work |
| V15 | 不确定性登记 | 每个非 answered 请求有 `U-<QID>-<status>`；不可读文件有 `U-unreadable-<doc>`；failures.unreadable 与 kb.unreadable 一致；manifest readable 与不可读集合互补 |
| V16 | 不可读文件缺口提示 | unreadable 条目带 rel_path/sha256 且与源文件一致；查询词命中不可读文件题名/文件名时 gaps 必须含 `unreadable_source` |

任一 FAIL → `verdict=FAIL`、`status=partial`、追加 `U-verify-fail`；`verify.json` 逐项保留问题列表（每项最多 12 条）。

## 7. 已知限制

- 不做 OCR：无文本层 PDF、图片、空文件只登记不提取。
- 只做抽取式作答：`quote` 必为原文子串；不生成原文没有的总结、推断与跨语言翻译（英文问题不命中中文文档正文，反之亦然）。
- 数值冲突检测基于数值字面（含千分位）比较，不识别同量纲换算；若同一答案多来源数值不同即判 `conflict`。
- 词项为英文词 + 中文 bigram，无词干化/同义词表（除受控词表标签），语义近义改写可能低于覆盖门槛而弃答——这是有意的保守取舍。
- 版本归组为确定性规则 + 启发式打分，不做语义级“同一作品”判断。
- `index`/`recovery` 请求在只读约束下只生成统计与声明，不执行文件级写操作（本技能不写输入）。

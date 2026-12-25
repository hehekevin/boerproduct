# result-schema — 结构、规则表、机检明细与契约映射

本文件是 `library-organizer`（文献与资料自动分类）的参考规则表。示例产物见 `examples/output/example-result.json`，完整演示见 `examples/README.md`。

## 1. 输出结构（`/app/output/result.json`）

顶层固定键：`case_id`、`status`（`complete` / `partial`）、`result`（明细）、`claims`、`uncertainties`、`changelog`；其余为 `output_contract.fields` 中声明的契约字段（按字段名/说明关键词自动映射，默认 10 个：`inventory / classification / tags / naming / version_groups / operations / search_answers / failures / report`，加上上述 `case_id/status/claims/uncertainties/changelog`）。未识别字段回退为 `result.summary` 并在 `result.contract_fill` 记 `fallback`。

`result` 明细键：

| 键 | 内容 |
|-|-|
| `inventory_summary` | 文件数、可读、文本可解析、元数据缺失数、格式分布、含 DOI/别名数 |
| `inventory` | 每份文件的 `doc_id/rel_path/sha256/size/format/text_status/encoding/meta_missing/flags/in_case_list` |
| `controls_used` | 实际读取到的规则控件（模板及来源、是否有 categories/tag_vocabulary、请求数） |
| `classification` | 每份 `doc_id/doc_type/topic/reasons/evidence` 与 `by_type` |
| `tags` | 每份 `doc_id/tags`（≤8 个）与标签来源 |
| `naming` | `template/source/directory_pattern/docs[{doc_id,new_name,target_rel}]` |
| `version_groups` | 组列表：`group_id/basis/confidence/keep/keep_version_label/members[{doc_id,role,version_label,score,reasons}]` |
| `dedup_summary` | `n_groups/n_multi_groups/n_keep/n_duplicates/n_superseded` |
| `operations` | 计划摘要 + 每步 apply/journal 记录 |
| `manifest` | 每份 `doc_id, source_rel, source_sha256, target, target_sha256, role, version_label, doc_type, metadata, status` |
| `organization` | `library_dir/by_role/by_type/tree/n_ops/n_final_verified` |
| `index` | `index.sqlite/index.json` 路径与行数统计 |
| `search_answers` | 每条请求 `request_id/question/kind/found/n_hits/answer/hits[]/gaps` |
| `recovery` | 回滚演练：`ok/n_removed/n_restored/n_error` 与前后对照 |
| `failures` | `skipped/conflicts/unreadable/unresolved/recovered` 分类清单 |
| `report` | 报告摘要（正文另写 `report.md`） |
| `summary` | 计数字典（供未识别契约字段回退） |
| `contract_fill` | 每个契约字段的填充状态 |
| `verification` | 机检结论（`verdict/n_passed/n_checks/failed`） |

## 2. 类型枚举与别名（`classify.py`）

| 规范类型 | 可识别别名（示例） | 典型规则词 |
|-|-|-|
| `journal-article` | journal / article / paper / 期刊 / 期刊论文 / research_article | journal, vol. N, issue N, pp. N, issn，或同时有 doi+journal |
| `preprint` | preprint / 预印本 / working paper | preprint, arxiv, biorxiv, medrxiv, ssrn, 预印本 |
| `conference-paper` | conference / proceedings / 会议 / 会议论文 | proceedings, conference, workshop, symposium, neurips, icml, cvpr, iclr, acl, emnlp |
| `thesis` | thesis / dissertation / 学位论文 / 硕士论文 / 博士论文 | thesis, dissertation, 学位论文, 毕业论文 |
| `supplement` | supplement / supplementary / 补充材料 / appendix | supplement, supporting information, appendix, 补充材料 |
| `dataset` | dataset / data / 数据集 | dataset, data repository, zenodo, dryad, figshare |
| `erratum` | erratum / corrigendum / retraction / 勘误 / 撤稿 | erratum, corrigendum, retraction, 勘误, 更正声明 |
| `report` | report / techreport / 报告 / 白皮书 | technical report, white paper, 技术报告 |
| `scan` | scan / scanned / 扫描件 / image | 无文本层、图片、加密或损坏文件 |
| `other` | misc / unknown / book / 其他 | 无任何信号时兜底 |

判定顺序：显式 `type` 元数据（先查别名表，再查规则词）→ `image` / `no_text_layer` / `encrypted` / `corrupt` → 文件名+标题（+期刊）关键词 → 正文前 6000 字关键词 → 有 DOI+期刊 → 有 DOI → `other`。每条写 `reasons: [{rule, pattern|hit|quote, source}]`。

## 3. 命名模板（`naming`）

- 占位符：`{author}`（第一作者姓，拉丁转写/中文原姓）、`{authors}`（全部作者）、`{year}`、`{title}`、`{shorttitle}`（标题前若干实词）、`{venue}`、`{journal}`、`{doi}`（`/` 转 `_`）、`{version}`、`{type}`、`{topic}`、`{id}`（`doc_id`）、`{stem}`（原文件名主干）、`{ext}`（含点）。
- 缺失降级：作者→`unknown`，年份→`nd`，DOI→`nodoi`，标题→原 `stem`，主题→`unsorted`。渲染后 `sanitize_filename`：去 `\/:*?"<>|` 与控制字符、空白转 `-`、全角/中文保留、连续 `-` 合并、截断 120 字符；同名追加 `-2`、`-3`。
- 模板来源：`case.json` 的 `naming_template / rename_template / name_template / filename_template / template`，或 `rules.*` 下同名键；都没有时默认 `{author}-{year}-{shorttitle}`，并在 `naming.source` 记 `default`。
- 目录规则：`categories/taxonomy/topics/directory_rules/class_scheme` 存在时为 `{topic}/{type}/{year}`，否则 `{type}/{year}`；主题未命中或年份缺失分别落在 `unsorted` / `unknown`。归档区固定为 `_archive/duplicates/` 与 `_archive/superseded/`（不按类型/年份分目录）。

## 4. 标签规则（`tags`）

- 来源：显式 `keywords/tags`（拆 `, ; ， ； /`）→ 受控词表 `tag_vocabulary`（每项可为字符串、`{term, aliases}` 或 `{term, keywords}`；别名合并到 `term`）→ 主题词 `topic:<topic>` → 类型 `type:<doc_type>`。
- 归一化：小写、去首尾空白、合并连续空白、同义合并、去重；总长 ≤ 8 个；没有信号时为空列表（不造标签）。
- 检索打分对标签字段加权（见 §7）。

## 5. 去重与版本（`versions.py`）

归组依据（并查集，多依据合并用 `+` 连接，顺序 `sha256,doi,title-author-year,alias`）：

1. `sha256` 相同 → 同组；
2. `doi` 相同且类型不是 `erratum/supplement`；
3. `norm_key(title 或别名)` 长 ≥ 8 且第一作者姓相同且年份差 ≤ 1；
4. 别名（`aliases` 或文内别名句）指向组内其他成员标题。

组内打分（`score_doc`）：

| 规则 | 分值 |
|-|-|
| 阶段词：published / camera-ready / conference / accepted / revised / preprint / draft | 4.0 / 3.8 / 3.5 / 3.2 /2.6 / 1.5 / 1.0 |
| 无阶段词时按类型基准：journal-article 4.0，conference-paper 3.5，thesis 3.0，其余 0.5 | — |
| 管理员注记保留（保留/以此为准/keep/official/正式版/最终版/定稿/final/current/最新版/use this） | +3.0 |
| 管理员注记作废（superseded/被替代/废弃/作废/旧版/old/deprecated/归档/不要用/replaced by/preliminary/草稿） | −3.0 |
| 版本号（`v2`、`第2版`、`ver 3`） | +0.3×n，上限 1.5 |
| 元数据完整度（有 DOI / 期刊 / 作者） | 各 +0.15 |

`keep` = 最高分；同分依次按版本号大、元数据更全、原路径字典序。角色：`keep`；`exact_duplicate`（与 keep 同 sha）；`superseded_version`（同组其余）。置信度：含 sha256 或 DOI → `high`（仅标题+作者+年份或含别名则 `medium`）；仅别名 → `medium`；其他 → `low`。

版本标签：`version_label` 由文件名、版本说明与类型词推断，形如 `published / camera-ready / conference / accepted / revised / v1 preprint / draft / thesis / supplement / dataset / report / unknown`。

## 6. 操作日志、回滚与索引

- `plan.json`：`ops[{op_id, doc_id, action, src_rel, dest_rel, sha256}]`，`action ∈ copy(keep) / archive_duplicate / archive_superseded`（全部是复制）。
- `_journal/journal.json`：`runs[{run_id, mode, started_at, n_copied, n_skipped, n_backup, items[...]}]`，每个 item 记 `op_id/doc_id/src_rel/dest_rel/sha256/result(copied|skipped_unchanged|overwritten_backup|failed)`。
- 覆盖前：目标已存在且 sha 不同 → 备份到 `_journal/backup/<相对路径>`，记 `overwritten_backup` 与 `conflicts`。
- `recovery.json`（`--mode rollback`）：删除本次 apply 的复制件、恢复被覆盖备份，记 `ok/n_removed/n_restored/n_error/items`。`--mode all` 在 apply 后自动做一次「回滚演练 → 重新 apply」，最终产物仍完整保留。
- `index.sqlite` 表：`documents(doc_id PK, title, authors, year, doi, journal, doc_type, topic, tags, work_group, role, version_label, path, src_rel, sha256, size, abstract, text_snippet)`、`works(group_id PK, keep_doc_id, n_docs, basis, confidence)`、`ops(op_id PK, doc_id, action, src_rel, dest_rel, sha256)`；`index.json` 为同内容的 JSON 视图。

## 7. 请求与问答（`search_answers`）

- 输入来源：`case.json` 的 `requests / searches / questions / queries / tasks / questions_to_answer / qa / followup_questions`（元素可为字符串或含 `id/question/query/filters/kind/type` 的对象），无则从 `task.md` 编号列表兜底。
- 请求类型 `kind`：`search`（默认，检索资料）、`index`（重建/统计索引）、`recovery`（回滚/恢复记录）。
- 检索：查询分词（英文按词、中文按 bigram），字段加权（标题/别名 > 标签/关键词 > 主题/类型/作者/期刊 > 摘要 > 正文片段），过滤器 `type/year/author/tag/topic/role/format`；排序按得分、再按 `keep` 优先与 `doc_id`；默认最多返回 10 条（`limit` 可指定）；`hits[].matched` 给出命中词，`gaps` 记录未命中原因或空结果说明。
- `index` 答案返回 `documents/works/ops` 行数；`recovery` 答案返回回滚演练的移除/恢复/错误计数与 `recovery.json`、`_journal/journal.json` 位置。

## 8. 独立机检明细（`verify.py`，V01–V14）

| 编号 | 名称 | 判定 |
|-|-|-|
| V01 | contract_fields_non_null | 所有契约字段存在且非 null |
| V02 | case_id_match | result 与 scan.json 的 case_id 一致 |
| V03 | status_consistent | `complete` 当且仅当全部操作 ok、幂等、索引 ok、回滚 ok |
| V04 | inventory_conservation | manifest 数 = 重新遍历 `/input` 的文件数（比 doc 集合与 sha） |
| V05 | library_files_identical | manifest 中每个目标文件存在且 sha 与源一致 |
| V06 | naming_valid_unique | 目标文件名无非法字符、无未替换占位符、唯一、与命名模板一致 |
| V07 | classification_dir_consistent | 归档件在 `_archive/duplicates|superseded`；keep 件路径含其 `type` 与 `year_dir` 且文件名 = `new_name` |
| V08 | dedup_version_integrity | 每组恰 1 个 keep；重复件与 keep 同 sha 且在归档区；keep 不在归档区；manifest 覆盖全部组 |
| V09 | metadata_traceable_no_fabrication | manifest 中非空 title（≥6 字）/DOI 可在 源文本、源文件名（内嵌 docProps/core.xml、PDF Info/文本层）、`case.json`、`task.md` 中找到 |
| V10 | idempotent_and_plan_match | 幂等复核 copied=0 且 manifest.target = plan.dest_rel |
| V11 | rollback_verified | `recovery.json` ok 且 n_error=0 且 n_removed>0 |
| V12 | index_consistent | 独立打开 sqlite：documents 行数=manifest 数、doc_id 集合一致、works 行数=组数、每行 path/sha/role 与 manifest 一致 |
| V13 | answers_grounded | 每个请求都有答案；search 命中项都是真实 doc_id；`found` 与 `n_hits` 一致 |
| V14 | report_numbers_consistent | `report.md` 存在且 ≥200 字，报告中的关键计数（输入数、组数、保留/重复/旧版本数、操作数、索引行数）与 result 一致 |

## 9. 契约字段关键词映射（`common.map_contract`）

按 `字段名 + 字段说明` 小写匹配，命中首个规则即取对应值；`case_id/status/result/claims/uncertainties/changelog` 直取顶层。≤3 字符的 ASCII 短词（如 `doi`、`id`）用词边界匹配，其余子串匹配。

| 关键词（任一命中） | 取值 |
|-|-|
| manifest, inventory, 清单, 文件列表, 文件目录, file_list, files, catalog | `result.manifest` |
| dedup, duplicate, version, 去重, 版本, 重复 | `result.version_groups` |
| naming, rename, 命名, 文件名, filename | `result.naming` |
| classif, directory, folder, tree, 分类, 目录, 归类, 结构, organiz/organis, 整理, 归档, archive | `result.organization` |
| tag, 标签, keyword, 关键词, vocab | `result.tags` |
| metadata, 元数据, 字段 | `result.manifest` |
| index, 索引, search, 检索, query, 查询, 问答, question, answer, 知识, knowledge | `result.search_answers` |
| operation, journal, 操作, 日志, log, 变更, change, record, 记录, evidence, 证据, hash, 哈希, 来源, source | `result.operations` |
| fail, skip, 失败, 跳过, conflict, 冲突, recovery, 恢复, 回滚, rollback, 异常 | `result.failures` |
| uncertain, 不确定, gap, 缺口, 局限, 限制 | `uncertainties` |
| report, 报告, summary, 总结, 摘要, 说明, 解读, explanation, verdict, 结论 | `result.report` |
| verif, 校验, 核验, verification | `result.verification` |
| n_, count, 数量, 统计 | `result.summary` |

## 10. 已知限制

- 只做「整理」，不做单篇精读、翻译、润色或文献检索发现。
- PDF 文本层解析为轻量实现（Info 字典、zlib 流 `Tj/TJ` 文本），不做 OCR；扫描件与加密 PDF 只能标 `scan` 并如实登记，不提取文字。
- `.xls/.doc/.ppt` 旧二进制、7z/rar 不解析，按 `binary` 记账；SQLite 只读取表名清单，不解释业务数据。
- 标题+作者+年份归组依赖标题长度 ≥ 8 的归一化 key，极短标题只按 sha256/DOI 归组；阶段打分是启发式排序，管理员注记优先于阶段词。
- 主题分类只认 `categories` 词表，不做开放域主题发现；标签受控词表需由案例提供，否则只取显式 keywords。

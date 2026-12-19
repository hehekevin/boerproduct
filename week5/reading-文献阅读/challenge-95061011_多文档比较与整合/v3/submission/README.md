# doc-compare-r5 — 多文档比较与整合 Skill（v3：逐字回证 + 六维可比性门控）

面向「同一研究问题的多篇论文」，产出**每格可回原文段落的共同字段比较矩阵 + 六维可比性判定 + 两两比较矩阵（pairwise）+ 冲突归因 + 不可比/未报告保留**。
相对 v2（doc-compare-r4）的核心变化：
1. **新增段落地基层**：`doc_index.py`（含 `pdf_text.py`）把 PDF/txt/md/csv/json 语料索引为稳定 `paragraph_id`（`p<页>-<段>`）的 `corpus.json` 与 `paragraphs.tsv`，支持 `--grep` 定位证据；`paragraph_id` 不再由模型自拟。
2. **新增抽取核验**：`extract_check.py` 对每格 `evidence.quote` 做逐字回证（标注段落命中/同文档他处/别文档/找不到），自动补缺格为 `not_reported`，校验数值格口径随值、`not_comparable` 原因必填。
3. **修复并增强引擎**：修掉 v2 `cmd_conflicts` 的 `diffs` 未定义（NameError 被异常降级吞掉，冲突候选实际未产出）；`--comparable` 输出六维 `classes/comparable_docs/comparable_pairs/comparable_subset/pooled/quantitative_pooling_allowed`；`metric_value` 等取值字段不再混入「口径定义」聚类；新增 `--render`（md/csv）与 `--finalize`（output_contract 语义补齐）。
4. **校验器重写为 C1–C14**：`verify_check.py`（`check_result.py` 兼容入口）14 项检查 + `--ablate` + `--emit-into`（写 `verification.md`/`verify_check.json`/`result.verification`，emit 后复算防自欺）。
5. **增益探针重写**：`gain_probe.py` 在真实 result 副本上做正常（14 项）vs `--ablate all`（仅 C1）双跑，注入 17 类污染 + 3 个边界；完整明细写 `gain_evidence.json`，result.json 写紧凑版。
6. **补齐交付文档**：新增 `SUBMISSION.md`、`examples/`、`resources/result-template.json`、`resources/checklist.md`；`resources/example-result.json` 由 v3 全流程实跑产出。

## 文件清单

| 文件 | 作用 |
|---|---|
| `SKILL.md` | Skill 本体（`name: doc-compare-r5`）：强制协议 7 条 + 八步流程 + schema + C1–C14 + 异常处置 |
| `scripts/build_skeleton.py` | Step 0 落骨架：case_id + output_contract 全键 + 工单/文档/字段/维度台账 |
| `scripts/doc_index.py` | Step 1 语料索引：`corpus.json` + `paragraphs.tsv` + `--grep` 检索（0 请求） |
| `scripts/pdf_text.py` | 纯标准库 PDF 文本抽取（Flate/LZW/ASCII85、ToUnicode CMap、逐页 Contents） |
| `scripts/extract_check.py` | Step 3 抽取核验：quote 逐字回证、补缺格、口径检查、输出 `papers_checked.json` |
| `scripts/compare_engine.py` | Step 4/5/6 确定性引擎：`--matrix/--comparable/--conflicts/--render/--finalize`（0 请求） |
| `scripts/verify_check.py` | Step 7 核验器：C1–C14 + gates + `--ablate` + `--emit-into` |
| `scripts/check_result.py` | 兼容入口（转发 verify_check） |
| `scripts/gain_probe.py` | 增益双跑（正常 vs `--ablate all`）+ 17 类污染反例 + 3 个边界 |
| `resources/field_dictionary.json` | 七组字段字典 + 六维映射 + 枚举（可复用） |
| `resources/example-workorder.json` | 合成公开示例工单（3 文档 × 12 字段 × 6 维） |
| `resources/result-template.json` | result.json 结构模板 |
| `resources/checklist.md` | 14 项核验 × 对应字段/产物的速查核对表 |
| `examples/example-case.json` / `examples/example-result.json` / `examples/README.md` | 最小调用示例（合成示例，**非正式答案**） |
| `worklog.md` | 版本迭代与设计动作记录 |
| `GITHUB_URL.txt` | 本作品 GitHub 公开链接（第一行）+ 指定文件（第二行） |

## 环境与调用

- Python 3.8+ 标准库即可（`json/re/csv/unicodedata/argparse/subprocess`），无第三方依赖、无网络。
- 评测：把本目录安装为 `/skills/weekly-skill`；输入在 `/input`（`case.json`、`comparison-workorder.json`、语料），工作区 `/app/work`，产物 `/app/output`。
- 完整命令见 `SKILL.md`「八步流程」；最小示例见 `examples/README.md`。

## 本地自测（v3 实跑结果，合成 3 文档 × 12 字段用例）

| 步骤 | 产物/判据 |
|---|---|
| build_skeleton | contract 5 键；documents 3；fields 12；dims 6；docs_with_file 3 |
| doc_index | docs 3；paragraphs 33；chars 2408；no_text_layer []；`--grep removed --doc D01` 命中 p1-3、p1-9 |
| papers.json（模型抽取） | 36 格 = 12 字段 × 3 文档：reported 33 / not_reported 2（D02 sample_size、D02 budget）/ not_comparable 1（D02 metric_value 保留原值 64.0 + 原因） |
| extract_check | `ok:true`；cells 36；coverage 33/2/1 missing_filled 0；quote_stats paragraph 34 / document 0 / other_document 0 / missing 0 / not_applicable 2；errors 0；warnings 0 |
| compare_engine --matrix | schema `compare/matrix@3`；matrix 36 格；coverage 36/33/2/1 |
| compare_engine --comparable | `metric/units=full`；`pollutant=subset_only`（D01/D02=methylene blue；D03=methyl orange）；`task/material/budget=not_comparable`；`comparable_subset=["D01","D02"]`；3 对 `comparable_pairs`；`pooled=false`；`quantitative_pooling_allowed=false` |
| compare_engine --conflicts | 2 个候选：`direction_conflict_candidate`（D01 up × D02 down，双方 quotes p1-11/p1-9，candidate_dimensions material/metric/task）+ `numeric_difference_candidate`（D01 92.5 % vs D03 88.0 %） |
| 模型裁决 | pairwise 18 条（3 对 × 6 维，其中 3 条 not_judged 因 D02 未报告 budget）；conflicts 2 条（CF1 归因 material，CF2 归因 pollutant，均双文档逐字引文）；consistent 1 条（3 篇引文）；partial 1 条（3 篇引文）；claims 4 条（3 multi + 1 single）；uncertainties 登记 2 not_reported + 1 not_comparable + 2 条冲突 |
| render / finalize | comparison_matrix.md + comparison_matrix.csv（36 数据行，3 列 × 12 行）；contract 5 键全非空 |
| verify_check | **PASS 14/14**，gates 全 true；重复运行仍 PASS（C13 幂等） |
| gain_probe | normal PASS(14 项) vs degraded PASS(1 项)，delta_checks=13；污染 **17/17** 正常抓到、退化 **17/17** 漏检；边界 **3/3**（干净基线/单检查项消融/复算确定性） |
| PDF 边界 | 真实 2 页 PDF 用例：doc_index 26 段（标题/章节/正文，含 section 归属），no_text_layer [] |

（自测为公开合成示例，仅证明流程与校验可运行；正式评分以平台固定案例实际运行结果为准。）

## 数据格式约定

- `corpus.json`：`{schema:"compare/corpus@3", docs:[{source_document_id,file,kind,pages,chars,no_text_layer,paragraphs:[{paragraph_id,page,kind,text,section,numbers}],sections,note}], stats}`
- `papers.json`：`{documents, fields, comparison_dimensions, cells:[{field_id,source_document_id,value,units,context,cell_status,evidence{source_document_id,paragraph_id,quote},incomparable_reason}]}`
- `result.json`：`{case_id,status,result{field_dictionary,matrix,pairwise,comparability,synthesis,coverage,gain_evidence},claims,uncertainties,changelog,verification,+ output_contract 全键}`
- 枚举：`cell_status∈{reported,not_reported,not_comparable}`；`pairwise.verdict∈{same,partial,different,not_judged}`；维度 verdict `∈{full,subset_only,not_comparable,N/A}`；`attribution_dimension∈{sample,method,metric,condition,object,scope,unattributable,material,pollutant,budget,task,units,dataset,design,population,instrument,other}`。

## v2 → v3 诊断与改动对照

| 问题（v2） | v3 处理 |
|---|---|
| `cmd_conflicts` 中 `diffs.append(fid)` 未初始化 → NameError 被 except 吞成 `{"ok":false,"degraded":…}`，冲突候选实际缺失 | 重写 `compute_conflicts`：`direction_conflict_candidate` + `numeric_difference_candidate`，实测 2 候选取证正确 |
| `paragraph_id` 由模型自拟，无法逐字回证 | `doc_index` 生成 `p1-3` 稳定段落号 + `paragraphs.tsv`；`extract_check` 逐字回证，verify C4 独立复验 |
| `--comparable` 逻辑冗余、`comparable_subset` 语义不清 | 输出六维 `verdicts` + `classes` + `comparable_docs` + `comparable_subset`（非阻塞维度同口径交集）+ `comparable_pairs` + `pooled/quantitative_pooling_allowed` |
| 取值字段混入口径聚类（metric_value 不同被判 not_comparable） | `dim_fields` 排除 `*_value` 取值字段，仅比定义类字段 |
| 契约键靠手写，易留 null | `--finalize` 按字段名语义补齐（dict/list/str 契约兼容） |
| 校验仅 8 类、无 ablate、无 emit、无 verification | `verify_check` C1–C14 + gates + `--ablate` + `--emit-into` + 复算防自欺 |
| `gain_probe` 只注入 5 类合成最小结果 | 在真实 result 副本上注入 17 类污染 + 3 边界，完整明细 + 紧凑 emit |
| 无 SUBMISSION.md / examples / checklist | 已补齐 |

## 已知限制

- 六维可比性按字段值归一化聚类（去括号、数字单位、标点后 lower），不是语义推理；同义不同写法可能被分成多类 → 归为 `subset_only/not_comparable`（保守方向，不会误合并）；模型可在 synthesis/uncertainties 补充语义说明。
- pairwise 条数 = C(n,2) × 维度数，文档多时需分维度写入（预算内 10 篇 × 6 维 = 270 条）。
- PDF 解析为纯标准库轻量实现：扫描件无文字层不 OCR（如实 not_reported + 登记）；复杂多栏/表格的段落切分可能偏粗，quote 仍以原文连续片段为准。
- 方向/数值冲突候选靠词表召回（up/down、limited to、decrease 等），不替代阅读；无法归因保留 `unattributable`。
- 对「同一论文多版本」「语料与工单主题不符」「仅 1 篇文档」等异常按异常表降级并在 uncertainties 如实登记。

## 维护

- 版本：v3 / `doc-compare-r5`（2026-12）。设计动作见 `worklog.md`。
- 脚本异常均降级为 JSON（退出码 0），判读看 `ok/verdict`；`verify_check` 在 FAIL 时退出码 1，按 `verification.md` 修 result 后重跑。
- 复用他人论文集合：替换 `resources/field_dictionary.json` 的字段定义即可，六维映射保持 task/metric/units/material/pollutant/budget。

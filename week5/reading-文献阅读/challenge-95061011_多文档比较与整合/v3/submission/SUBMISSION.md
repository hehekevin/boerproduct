# SUBMISSION — 多文档比较与整合（doc-compare-r5 / v3）

## 好任务：解决什么真实问题，为什么值得做

读一组围绕同一问题的论文时，最容易出的错不是「没读」，而是四种对不齐：
**对不齐**（各篇字段各写各的，无法逐格对照）、**填不准**（把 A 论文的值安到 B 论文头上，或单位/条件/指标口径不随值走）、
**说不清**（结论一致或冲突时说不出来自样本、方法、条件、材料、污染物还是指标）、**查不回**（一个数给不出原文哪一页哪一段，别人无法复核）。
科研综述、实验选型、材料/催化剂筛选都依赖这种比较；而基础 Agent 写综述常把多篇论文压成「单篇摘要拼接」，甚至把不同染料、不同光源、不同浓度下的去除率直接平均或排序，造成隐性错误结论。

本题（organizer revision v2 明文要求）给定 `/input/comparison-workorder.json`（文档集合 + 共同字段 + 六维比较维度）与全部语料，
要求：共同字段比较矩阵的每格绑定 `source_document_id` + `paragraph_id`；在定量综合前检验 **task / metric / units / material / pollutant / budget** 六维可比性；保留全部 `not_comparable` 与 `unreported` 条件；**不合并不同数据集/染料**；单篇摘要不算多文档比较。值得做，因为它把「多文档比较」从口头方法变成可复核、可复跑、可抽样核对的工程化产物。

## 好作品：方案/Skill 怎么用，关键流程、输入输出与适用条件

**Skill**：`doc-compare-r5`（`SKILL.md` + 8 个纯标准库脚本 + 字段字典/模板/示例，0 模型请求的确定性步骤全部下沉为脚本）。

**流程（八步，脚本 0 请求）**
1. `build_skeleton.py`：读 `case.json` + `comparison-workorder.json`，落 `result.json` 骨架（case_id + output_contract 全键）与台账，此后 result.json 始终存在可解析。
2. `doc_index.py`（含 `pdf_text.py`）：索引全部语料为带稳定 `paragraph_id`（`p<页>-<段>`）的 `corpus.json` + `paragraphs.tsv`；`--grep` 定位证据。**段落号来自脚本，不是模型编的。**
3. 模型逐格抽取 `papers.json`（docs × fields）：`value/units/context/cell_status/evidence{source_document_id, paragraph_id, quote（逐字原文）}/incomparable_reason`。
4. `extract_check.py`：逐字回证 quote（标注段落命中/同文档他处/别文档/找不到），自动补缺格为 `not_reported`，校验数值格口径随值与 `not_comparable` 原因，`ok:true` 才放行。
5. `compare_engine.py --matrix/--comparable/--conflicts`（0 请求）：组装矩阵；六维可比性（`full/subset_only/not_comparable/N/A` + `classes` + `comparable_subset` + `comparable_pairs` + `pooled:false` + `quantitative_pooling_allowed`）；方向/数值冲突候选（带双方 quotes 与归因候选字段）。
6. 模型只做裁决：`pairwise`（文档对 × 维度，非 not_judged 须双方逐字引文）、`conflicts` 归因（`attribution_dimension` + 解释 + 双方逐字引文）、`synthesis`（consistent/partial 每条 ≥2 篇逐字引文）、`claims`、`uncertainties`（每个 not_reported/not_comparable 格登记）。
7. `--finalize` 按 output_contract 键语义补齐 → `--render` 产 `comparison_matrix.md` / `.csv`。
8. `verify_check.py` 14 项（C1–C14，含 corpus 逐字回证、六维门控、禁混池、coverage 一致性、交付物渲染、verification 防自欺）→ `gain_probe.py`（正常 vs 退化双跑 + 17 污染 + 3 边界）→ 复跑 verify 确认 PASS。

**输入**：`/input/case.json`、`/input/comparison-workorder.json`、`/input` 语料（PDF/txt/md/csv/json，真实论文无需预抽取层）、`task.md`。
**输出**：`/app/output/result.json`（契约全键 + status/claims/uncertainties/changelog/verification/gain_evidence）、`comparison_matrix.md`、`comparison_matrix.csv`、`verification.md`、`verify_check.json`、`gain_evidence.json`。
**适用条件**：同一研究问题的 3–10 篇论文比较（综述、材料筛选、方法对照、实验条件对齐）；仅 1 篇不构成比较多文档（按异常表降级）；扫描件无文字层如实 not_reported 不 OCR 编造。纯 Python 3 标准库，无网络依赖。

## 好效果：有无对比与可核验证据

**1) v2 → v3 的实际缺陷修复（可复核）**
- v2 `compare_engine.py` 的 `cmd_conflicts` 中 `diffs` 未初始化 → NameError 被 `except` 吞成 `{"ok":false,"degraded":…}`，冲突候选实际缺失；v3 重写后在合成用例上实测产出 2 个候选（方向冲突 D01↑×D02↓ 带双方 quotes；数值差 D01 92.5 % vs D03 88.0 %）。
- v2 `paragraph_id` 由模型自拟无法逐字回证；v3 由 `doc_index` 生成 33 段稳定编号并实测 34/34 引文在标注段落逐字命中（0 error / 0 warning）。
- v2 `metric_value` 取值字段混入口径聚类，导致三篇论文「指标」被误判不可比；v3 排除 `*_value` 后 `metric=full`、`units=full`、`pollutant=subset_only(D01/D02=methylene blue)`、`task/material/budget=not_comparable`，`comparable_subset=["D01","D02"]`、`pooled=false`、`quantitative_pooling_allowed=false`，与题面「不合并不同染料/材料/条件」一致。
- v2 契约键靠手写常留 null；v3 `--finalize` 实测 5/5 契约键全部非空。

**2) 校验层增益（`gain_probe.py` 正常 vs 退化真跑）**
- 正常模式 14 项全开：真实 result **PASS 14/14**，门控全 true；
- 退化模式 `--ablate all`（仅保留 C1）：`checks_executed` 1 项，delta = **13 项**；
- 17 类污染反例（漏格 / 编造引文 / 引文定位错段 / 数值格缺口径 / not_comparable 缺原因 / not_reported 带值 / pairwise 单文档引文 / 冲突同文档 / 冲突缺归因 / 混池 pooled=true / 维度 pending / coverage 造假 / 跨文档 claim 单证据 / 综合条目单篇引文 / 未报告未登记 / verification 自欺 / 交付物缺失）：正常模式 **17/17 抓到且命中预期检查项 C3–C14**，退化模式 **17/17 漏检**；
- 边界 3/3：干净基线 PASS；单检查项消融（注入编造引文 + `--ablate C4` → PASS 且执行 13 项，全开 FAIL[C4]）；复算确定性（两次结果一致、C13 幂等通过）。
- 声明边界：这是「Skill 校验层两模式对照」，不等于平台「基础 Agent vs 参赛 Skill」白板对照；平台对照由平台生成。

**3) 产物实测（公开合成 3 文档 × 12 字段用例）**
- 36 格：reported 33 / not_reported 2（D02 sample_size、budget）/ not_comparable 1（D02 metric_value=64.0 保留原值 + 不可比原因），未丢一格；
- pairwise 18 条（3 对 × 6 维，3 条 not_judged 因 D02 未报告 budget）；conflicts 2 条（均双文档逐字引文 + 归因维度 + 解释）；consistent/partial 各 1 条（各 ≥3 篇引文）；claims 4 条（3 multi + 1 single）；
- `comparison_matrix.md/csv` 覆盖全 3 文档 × 12 字段、36 行格级明细；真实 2 页 PDF 用例索引 26 段可 grep 定位。

**为何相对基础 Agent 更可信**：基础 Agent 容易（a）漏格/缺字段，（b）改写原文当引文，（c）把不同染料/光源的去除率直接排序或平均，（d）给不出段落定位；本 Skill 用「段落索引 → 逐格引文回证 → 六维可比性门控 → 双文档引文冲突归因 → 14 项机检 + 17 污染自测」把上述四类错误变成可自动拦截的硬约束，失败项带清单可逐条修，整个过程 0 额外模型请求（脚本全部确定性）。

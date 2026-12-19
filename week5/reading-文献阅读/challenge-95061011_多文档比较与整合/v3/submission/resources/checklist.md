# 交付前核对清单（doc-compare-r5 / v3）

## A. 流程顺序
- [ ] A1 已跑 `build_skeleton.py`，`/app/output/result.json` 存在且含 `case_id` + `output_contract` 全键
- [ ] A2 已跑 `doc_index.py`，`/app/work/corpus.json` 与 `/app/work/paragraphs.tsv` 存在
- [ ] A3 `papers.json` 格数 = 工单 documents × fields，无重复、无未知字段/文档
- [ ] A4 `extract_check.py` 输出 `ok:true`（errors 为空；或 errors 已修后重跑）
- [ ] A5 已跑 `compare_engine.py --matrix/--comparable/--conflicts`
- [ ] A6 模型已补 pairwise / synthesis / claims / uncertainties / coverage
- [ ] A7 已跑 `--finalize`（契约键全非空）与 `--render`（md/csv 存在）
- [ ] A8 已跑 `verify_check.py --emit-into` 得 PASS；已跑 `gain_probe.py --emit-into`；最后再跑一次 verify 仍 PASS

## B. 内容核对
- [ ] B1 每格 `evidence.quote` 从 paragraphs.tsv 原文连续复制，段落号对应
- [ ] B2 数值格有 `units` 或 `context`
- [ ] B3 `not_reported` 不带值；`not_comparable` 保留原值 + `incomparable_reason`
- [ ] B4 pairwise 非 `not_judged` 有 pair 双方各一条引文；任一方未报告用 `not_judged`+note
- [ ] B5 conflicts 每条 ≥2 条来自不同文档的引文 + `attribution_dimension`（枚举）+ `attribution` 解释
- [ ] B6 synthesis.consistent/partial 每条 ≥2 篇文档引文（不是单篇摘要）
- [ ] B7 claims：多文档声明 ≥2 篇证据；claim_id 不重复
- [ ] B8 `uncertainties.unreported/conflicts` 登记每个 not_reported / not_comparable 格（含文档号与字段名）；`summary` 非空
- [ ] B9 `comparability.pooled=false`（除非六维全 full 且子集=全部文档，且仍建议 false）；存在非 full 维度时 `quantitative_pooling_allowed=false`
- [ ] B10 无将不同染料/材料/条件/数据集的数值合并、平均或排序的表述
- [ ] B11 `status` 如实（success / partial / failed + reason）

## C. 14 项检查对应（verify_check.py）
- [ ] C1 contract_complete：case_id + 通用字段 + output_contract 全键非空
- [ ] C2 status_enum：status 合法；非 success 有 status_reason
- [ ] C3 matrix_coverage：全格覆盖、无重复/未知
- [ ] C4 evidence_verbatim：quote 在标注段落逐字命中（文档一致、≥6 归一化字符）
- [ ] C5 cell_semantics：reported 有值/口径随值；not_reported 空值；not_comparable 原值+原因
- [ ] C6 pairwise_verified：verdict 合法 + 双文档逐字引文
- [ ] C7 conflicts_attributed：双文档 quotes ≥2 + 归因维度枚举
- [ ] C8 claims_verified：定位引文 + 多文档 ≥2 篇
- [ ] C9 comparability_gated：六维齐全非 pending、classes 自洽、禁混池、子集不跨类
- [ ] C10 synthesis_multidoc：consistent/partial 双文档引文
- [ ] C11 unreported_retained：未报告/不可比格在 uncertainties 登记
- [ ] C12 coverage_counts：统计与实数一致
- [ ] C13 verification_truthful：verification 与复算一致
- [ ] C14 outputs_rendered：comparison_matrix.md/csv 覆盖全文档/字段/格；result.json ≤256KB

## D. 交付物与合规
- [ ] D1 SKILL.md 有效 YAML frontmatter（name/description）
- [ ] D2 脚本 ≤8 个且 py_compile 通过；无 `__pycache__`
- [ ] D3 纯文本 UTF-8，≤50 文件、单文件 ≤500KB、总量 ≤2MB、无符号链接、无二进制
- [ ] D4 SUBMISSION.md 含好任务/好作品/好效果；GITHUB_URL.txt 第一行为公开链接（未登录可访问）
- [ ] D5 未写入账号凭证/API Key，未提交预制正式答案

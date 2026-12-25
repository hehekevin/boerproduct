# 文献与资料整理报告

## 1. 盘点与总体结论
- 输入文件 9 份（可读 9 份、文本可解析 9 份），全部纳入清单并记录 sha256；本产物位于输出目录，不改动输入。
- 分类：journal-article 2 份、preprint 2 份、dataset 1 份、supplement 1 份、other 1 份、conference-paper 1 份、thesis 1 份。
- 去重与版本：共 6 组，多成员组 1（保留 6 份，完全重复归档 1 份，旧版本归档 2 份），未删除任何文件。

## 2. 分类与命名
- 目录规则：`{topic}/{type}/{year}`；命名模板：`{author}-{year}-{shorttitle}`（来源：case:naming_template）。
- downloads/smith et al. - 2022 - Attention Networks (published).md → `library/bioinformatics/journal-article/2022/Smith-2022-attention-networks-for-protein-structure-prediction.md`（journal-article；标签：protein structure、deep learning、attention、type:journal-article、topic:bioinformatics）
- downloads/smith_attention (1).md → `library/_archive/duplicates/Smith-2022-attention-networks-for-protein-structure-prediction-2.md`（journal-article；标签：protein structure、deep learning、attention、type:journal-article、topic:bioinformatics）
- inbox/attention_preprint_v1.md → `library/_archive/superseded/Smith-2021-attention-networks-for-protein-structure-prediction.md`（preprint；标签：protein structure、deep learning、attention、type:preprint、topic:bioinformatics）
- inbox/dataset_readme.md → `library/bioinformatics/dataset/2022/Smith-2022-benchmark-dataset-for-protein-contact-maps.md`（dataset；标签：protein structure、dataset、benchmark、type:dataset、topic:bioinformatics）
- inbox/supplementary_materials.md → `library/bioinformatics/supplement/2022/Smith-2022-supplementary-information-for-attention-networks-for.md`（supplement；标签：protein structure、type:supplement、topic:bioinformatics）
- inbox/无标题扫描件.txt → `library/unsorted/other/unknown/unknown-nd-无标题扫描件.txt`（other；标签：无）
- misc/attention_neurips.md → `library/_archive/superseded/Smith-2022-attention-networks-for-protein-structure-prediction.md`（conference-paper；标签：protein structure、attention、type:conference-paper、topic:bioinformatics）
- misc/ct_physics_note.txt → `library/medical-imaging/preprint/2023/Chen-2023-low-dose-ct-denoising-with-self-supervised-learning.txt`（preprint；标签：ct denoising、self-supervised、medical imaging、type:preprint、topic:medical-imaging）
- misc/李-2023-低剂量CT噪声抑制.md → `library/medical-imaging/thesis/2023/李雷-2023-基于自监督学习的低剂量ct噪声抑制研究.md`（thesis；标签：CT去噪、自监督、医学影像、type:thesis、topic:medical-imaging）

## 3. 去重与版本关系
- G01（依据 sha256+doi+title-author-year，置信度 high）：保留 D01；成员 D01=published(keep)；D02=published(exact_duplicate)；D03=v1 preprint(superseded_version)；D07=conference(superseded_version)

## 4. 操作记录与可回滚性
- 计划 9 个操作（全部为复制，不删除）：keep×6、exact_duplicate×1、superseded_version×2。
- 回滚演练：移除 9、恢复备份 0、错误 0，结果 通过；随后重新应用并验证幂等（无需改动）。

## 5. 索引与检索
- 索引：index.sqlite（documents 9 行、works 6 行）。
- Q01 [search]：找到 5 份匹配资料： 1. Attention Networks for Protein Structure Prediction（2022，journal-article，保留；命中：protein、structure、prediction）→ library/bioinformatics/journal-article/2022/Smith-2022-attention-networks-for-protein-structur…
- Q02 [search]：找到 2 份匹配资料： 1. Low-dose CT denoising with self-supervised learning（2023，preprint，保留；命中：ct、denoising）→ library/medical-imaging/preprint/2023/Chen-2023-low-dose-ct-denoising-with-self-supervised-learning.txt 2. 基于自监督学习的低剂…
- Q03 [index]：索引已从清单重建：documents 9 行、works 6 行、ops 9 行（index.sqlite / index.json）。
- Q04 [recovery]：已在工作副本中完成 apply → rollback → re-apply 回滚演练：移除 9 个文件、恢复备份 0 个、错误 0，回滚校验 通过；正式产物仍保留在 library/，回滚记录见 recovery.json，操作日志见 _journal/journal.json。

## 6. 不确定性与限制
- 5 份文件存在缺失元数据字段（已如实留空并按文件名降级命名，未猜测补造）
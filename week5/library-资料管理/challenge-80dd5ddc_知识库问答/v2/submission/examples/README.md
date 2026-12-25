# examples（示意，非正式答案）

本目录是一组合成的 9 文档演示资料库与实跑产物，用于说明输入形态与输出结构，**不是**评测用正式案例，也不预置任何评测答案。

## 输入 `input/`

9 份合成文件 + 控制文件 `case.json` + `task.md`，覆盖题面提到的典型情形：

| doc_id | 文件 | 情形 |
|-|-|-|
| D01 | `downloads/smith et al. - 2022 - Attention Networks (published).md` | 正式版期刊论文（保留件，keep，published） |
| D02 | `downloads/smith_attention (1).md` | 同一篇的重复下载副本（同 sha256 → exact_duplicate，副本名罚分 −0.5 未抢到 keep） |
| D03 | `inbox/attention_preprint_v1.md` | 旧版预印本 v1（同 DOI → superseded_version） |
| D04 | `inbox/dataset_readme.md` | 数据集说明（dataset，keep） |
| D05 | `inbox/supplementary_materials.md` | 补充材料（supplement，keep），含消融数值 0.72→0.64 |
| D06 | `inbox/扫描件_未导出文本.txt` | 0 字节、无文本层扫描件（other，keep，readable=false，n_units=0） |
| D07 | `misc/attention_graph_neurips.md` | 会议版（conference，keep），与 D01 构成 Q03 数值冲突（20,000 vs 12,000） |
| D08 | `misc/ct_physics_note.txt` | 医学影像预印本，含 `Alias: Self-supervised low-dose CT image denoising` 别名句 |
| D09 | `misc/李-2023-低剂量CT噪声抑制.md` | 中文学位论文，中文元数据（峰值信噪比提高 2.1 dB，SSIM 0.93）与「曾用标题」别名 |

- `case.json`：`case_id=demo-kb-qa-001`，`naming_template={author}-{year}-{shorttitle}`，`categories`（bioinformatics / medical-imaging），`tag_vocabulary`（含同义别名），**12 条 requests**（Q01 列表、Q02 数值、Q03 数值冲突、Q04 中文数值、Q05 数值、Q06 yesno、Q07 compare、Q08 数值、Q09 中文、Q10 `action:index`、Q11 `action:recovery`、Q12 列表并带 `year:2024` 过滤），**18 个** `output_contract.fields`（含 descriptions）。
- `task.md`：中文任务说明（只读、逐字引文与定位、重复件与历史版本合并到保留件、不可读如实登记、结构化 result.json）。

## 输出 `output/`（五步流水线实跑结果，路径已归一化为 `/input`、`/app/...`）

- `example-result.json`：`status=complete`，18 个契约字段全部非空，`result.verification.verdict=PASS`（16/16），`result.contract_fill` 全部 `qa:*`/`top-level`；含 `result` 下 `inventory/classification/tags/naming/version_groups/dedup_summary/knowledge_base/search_scope/retrieval/answers/citations/gaps/confidence_summary/manifest/operations/failures/report/summary` 明细。
- `report.md`：6 节中文问答报告（盘点 + “统计：”行、检索范围与方法、逐题问答含 `### QID` 与 `[Cxxx]`、版本与重复文件处置、不可读与不确定性、复现）。
- `verify.json`：16 项独立机检明细（16/16 通过：V01–V16）。
- `answers.json`：12 条请求的完整回答（每条含 `status/qtype/confidence/answer_text/claims/gaps/retrieval`）；`kb_index.json`：索引摘要（docs 9 条、units_digest 33 条、指纹）；`raw_snapshot.json`：输入清单快照（rel_path/sha256/size/format/text_status）。

演示数据下的实际数字：9 份文件 → 可检索 8 份（D06 不可读）；类型 7 类；版本组 7 个（G01 多成员：keep D01、exact_duplicate D02、superseded_version D03，basis=`sha256+doi+title-author-year`；其余 6 组单成员）；段落单元 33 个；12 条请求：answered 9（含 index/recovery 各 1）、insufficient_evidence 2（Q08 no_evidence、Q09 no_evidence+unreadable_source）、conflict 1（Q03）；逐字引文 12 条（C001–C012）；置信分布 high 6 / medium 4 / low 2。

## 复现方式

在 `submission/` 目录下执行：

```bash
OUT=./_selfcheck && rm -rf "$OUT" && mkdir -p "$OUT"
python3 scripts/scan.py     --case examples/input/case.json --input-root examples/input --out "$OUT/result.json" --work-dir "$OUT/work" --out-dir "$OUT"
python3 scripts/classify.py --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json"
python3 scripts/versions.py --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json"
python3 scripts/qa.py       --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json"
python3 scripts/verify.py   --result "$OUT/result.json" --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT"
```

输出由输入内容与规则决定，换一批文件结果随之变化；本目录产物不参与任何计算。

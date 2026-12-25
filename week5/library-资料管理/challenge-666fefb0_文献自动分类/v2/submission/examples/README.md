# examples（示意，非正式答案）

本目录是一组合成的 9 文档演示资料库与实跑产物，用于说明输入形态与输出结构，**不是**评测用正式案例，也不预置任何评测答案。

## 输入 `input/`

9 份合成文件 + 控制文件 `case.json` + `task.md`，覆盖题面提到的典型情形：

| doc_id | 文件 | 角色 |
|-|-|-|
| D01 | `downloads/smith et al. - 2022 - Attention Networks (published).md` | 正式版期刊论文（保留件，keep） |
| D02 | `downloads/smith_attention (1).md` | 同一篇的重复下载副本（同 sha256 → exact_duplicate） |
| D03 | `inbox/attention_preprint_v1.md` | 旧版预印本 v1（同 DOI → superseded_version） |
| D04 | `inbox/dataset_readme.md` | 数据集说明（dataset，keep） |
| D05 | `inbox/supplementary_materials.md` | 补充材料（supplement，keep） |
| D06 | `inbox/无标题扫描件.txt` | 无元数据、无标题（other，保持原名降级 `unknown-nd-…`） |
| D07 | `misc/attention_neurips.md` | 会议版（同标题+作者+年份 → superseded_version） |
| D08 | `misc/ct_physics_note.txt` | 医学影像预印本，正文含「曾用标题」别名 |
| D09 | `misc/李-2023-低剂量CT噪声抑制.md` | 中文学位论文，中文元数据与别名 |

- `case.json`：`case_id=demo-library-001`，`naming_template={author}-{year}-{shorttitle}`，`categories`（bioinformatics / medical-imaging），`tag_vocabulary`（含同义写法），4 条 requests（Q01 检索 protein structure prediction；Q02 CT denoising + year 2023；Q03 重建索引；Q04 恢复/回滚记录），14 个 `output_contract.fields`。
- `task.md`：中文任务说明。

## 输出 `output/`（五步流水线实跑结果，路径已归一化为 `/app/...`）

- `example-result.json`：`status=complete`，`verify.verdict=PASS`，14 个契约字段全部非空；含 `result.manifest / classification / tags / naming / version_groups / operations / search_answers / recovery / failures / report` 明细。
- `report.md`：脚本生成的中文整理报告（盘点结论、分类与命名前后对照、版本组、操作与回滚、索引与问答、不确定性）。
- `verify.json`：14 项独立机检明细（14/14 通过）。
- `answers.json`：4 条请求的完整回答与命中列表；`plan.json`：9 条复制操作计划（keep 6、归档 3）；`index.json`：索引 JSON 视图（sqlite 二进制文件不随包提交）；`recovery.json`：回滚演练记录；`raw_snapshot.json`：输入清单快照。

演示数据下的实际数字：9 份文件 → 分类 7 类；6 组（多成员组 1：keep 1、重复件 1、旧版 2）；9 个复制操作（keep 6、exact_duplicate 1、superseded_version 2）；回滚演练移除 9、恢复 0、错误 0；重新应用幂等（0 复制）；索引 documents 9 行 / works 6 行 / ops 9 行；4 条请求全部作答。

## 复现方式

在 `submission/` 目录下执行：

```bash
OUT=./_selfcheck && rm -rf "$OUT" && mkdir -p "$OUT"
python3 scripts/scan.py     --case examples/input/case.json --input-root examples/input --out "$OUT/result.json" --work-dir "$OUT/work" --out-dir "$OUT"
python3 scripts/classify.py --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json"
python3 scripts/versions.py --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json"
python3 scripts/organize.py --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --out "$OUT/result.json" --mode all
python3 scripts/verify.py   --result "$OUT/result.json" --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT"
```

输出由输入内容与规则决定，换一批文件结果随之变化；本目录产物不参与任何计算。

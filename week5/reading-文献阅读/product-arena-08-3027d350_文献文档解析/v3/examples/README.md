# examples/（合成示意，非正式案例结果）

## 文件
- `example-case.json`：合成输入目录里的 `/input/case.json`（`case_id=demo-pdfparse-001`，`output_contract` 为标准六键）。
- `example-result.json`：用本包 v3 全链在合成 2 页文本层 PDF 上实际跑出的 `result.json`（含 `validator_verdict=PASS`、14 项 `self_check`、`gates`、`gain_evidence`）。

## 为什么没有示例 PDF
交付规范只允许 UTF-8 文本文件（≤50 个、单文件 ≤500KB、禁二进制）。示例 PDF 是二进制，因此不随包分发；
自测时用任意**带文本层**的科研 PDF 即可（`/input/*.pdf`），链路由 `build_skeleton` 自动发现 PDF。

## 示例 PDF 的版面（用于对照预期输出）
2 页：页眉「Journal of Demo Research 2026, 12(3): 45-58」（两页重复，页首带 y=760）、页码 `1`/`2`（y=40）、
标题+作者+Abstract、第 1 页双栏（左栏 Introduction 5 行含 `Figure 1.`，右栏 Methods 5 行含 `Table 1.`）、
公式行 `sigma = sigma0 exp(-Ea / kT)   (1)`、**用 `m/l` 线段画出的 4 行 × 3 列网格**（Sample/Coating/sigma (mS/cm)；S1 None 1.2；S2 LiNbO3 2.8；S3 Al2O3 2.1）、
第 2 页 Results/Figure 2./Conclusion/References + [1][2]。

## 预期实测（本包 v3 全链）
| 步骤 | 输出摘要 |
|---|---|
| build_skeleton | contract_fields=6，pdfs_found=1，写 result 骨架 + ledger.json + skill_marker.json |
| pdf_extract | `pages=2 chars=1108` |
| pdf_structure | pages=2 headings=6 figs=2 tables=1 refs=2 **hf_removed=4** two_col=1 undecodable=0 |
| table_parse | `n_tables=1 pages_with_tables=[1] filled_cells=12 merged_result=1`（v2 在这里是 `n_tables=0`） |
| verify_check | `validator_verdict=PASS problems=0 applied=14/14 gates 全 true unbacked=0` |
| gain_probe | normal=PASS(14 项) / degraded=PASS(3 项)，delta=11，污染反例 **7/7 正常抓到、7/7 退化漏检** |

注：v2 的 table_parse 只认 `re` 矩形算子，对本示例的 `m/l` 线段网格返回 0 张表；v3 已修复并补齐单元格文本。

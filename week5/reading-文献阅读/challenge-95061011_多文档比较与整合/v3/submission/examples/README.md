# 最小调用示例（合成公开示例，非正式评测答案）

本目录仅演示接口与完整流程：`example-case.json`（公开示例 case，contract 5 键）、`example-corpus.json`（3 篇合成短文索引的 corpus）、`comparison_matrix.md/.csv`（渲染产物）与 `example-result.json`（由 v3 全流程实跑产出的示例结果，已加 `_example_note` 标注）。
合成语料为 3 篇短文 D01/D02/D03（g-C3N4 复合材料 MB 可见光 92.5 % / 商用 TiO2 UV pH3 64.0 % / g-C3N4 MO 88.0 %），字段定义见 `../resources/example-workorder.json` 与 `../resources/field_dictionary.json`；公开合成示例仅示意接口，不冒充正式评测案例。
可离线复核示例结果（无需重跑模型抽取）：
```bash
python3 <skills>/scripts/verify_check.py --result examples/example-result.json \
  --workorder resources/example-workorder.json --case examples/example-case.json \
  --corpus examples/example-corpus.json --out-dir examples --out examples/example_verify.json
# → {"verdict": "PASS", "checks_executed": 14, "checks_passed": 14, ...}
```

## 一键流程（把 S 设为技能脚本目录，W=/app/work，O=/app/output）
```bash
S=<skills>/scripts; W=/app/work; O=/app/output
python3 $S/build_skeleton.py --case examples/example-case.json --input-root /input --out $O/result.json --work-dir $W
python3 $S/doc_index.py --work-dir $W --input-root /input
# 模型读取 $W/corpus.json + $W/paragraphs.tsv，逐格写 $W/papers.json（36 格 = 3 文档 × 12 字段）
python3 $S/extract_check.py --papers $W/papers.json --corpus $W/corpus.json \
  --workorder /input/comparison-workorder.json --out $W/extract_report.json --annotated $W/papers_checked.json
python3 $S/compare_engine.py --matrix $W/papers_checked.json > $W/matrix_raw.json
python3 $S/compare_engine.py --comparable $W/papers_checked.json > $W/comparable_raw.json
python3 $S/compare_engine.py --conflicts $W/papers_checked.json > $W/conflicts_raw.json
# 模型按引擎产物补齐 result.json 的 matrix/pairwise/comparability/synthesis/claims/uncertainties/coverage
python3 $S/compare_engine.py --finalize $O/result.json --case /input/case.json --out-dir $O
python3 $S/compare_engine.py --render $O/result.json --out-dir $O
python3 $S/verify_check.py --result $O/result.json --workorder /input/comparison-workorder.json \
  --case /input/case.json --corpus $W/corpus.json --out-dir $O --emit-into
python3 $S/gain_probe.py --result $O/result.json --workorder /input/comparison-workorder.json \
  --case /input/case.json --corpus $W/corpus.json --out-dir $O --emit-into
python3 $S/verify_check.py --result $O/result.json --workorder /input/comparison-workorder.json \
  --case /input/case.json --corpus $W/corpus.json --out-dir $O --emit-into
```

## 示例判据（合成用例实测）
- `extract_check`：`{"ok": true, "cells": 36, "coverage": {"reported":33,"not_reported":2,"not_comparable":1}, "quote_stats": {"paragraph":34,"document":0,"other_document":0,"missing":0,"not_applicable":2}, "n_errors": 0}`
- `compare_engine --comparable`：`metric/units=full`；`pollutant=subset_only`；`task/material/budget=not_comparable`；`comparable_subset=["D01","D02"]`；`pooled=false`；`quantitative_pooling_allowed=false`
- `compare_engine --conflicts`：2 候选（方向冲突 D01↑×D02↓；数值差 D01 92.5 % vs D03 88.0 %）
- `verify_check`：`PASS 14/14`
- `gain_probe`：`normal 14 项 vs degraded 1 项`，`caught 17/17`，`missed_by_degraded 17/17`，`boundary_ok true`

`example-result.json` 节选（完整见文件）：
```json
{"field_id":"metric_value","source_document_id":"D01","value":"92.5","units":"%","cell_status":"reported",
 "evidence":{"source_document_id":"D01","paragraph_id":"p1-9",
             "quote":"The composite catalyst removed 92.5 % of methylene blue within 60 min at pH 7."}}
```

# examples（示意，非正式答案）

本目录是一组合成演示数据与实跑产物，用于说明输入形态与输出结构，**不是**评测用正式案例，也不预置任何评测答案。

## 输入 `input/`

- `bp_study.csv`：合成血压研究数据 61 行，含 `group`（control/treatment）、`age`、`sbp_before (mmHg)`、`sbp_after (mmHg)`、`cholesterol (mmol/L)`，故意注入 3 个缺失标记、1 条完全重复行、1 个离群值、1 个单位写在表头括号中。
- `case.json`：4 条显式分析请求（组间比较、配对比较、相关、含类别预测子的 OLS 回归），`alpha=0.05`，12 个契约字段，`data_dictionary` 给胆固醇单位。
- `task.md`：中文任务说明。

## 输出 `output/`

- `example-result.json`：在本地用五步流水线实跑得到（路径已归一化为 `/app/...` 以便阅读），`status=complete`，`verify.verdict=PASS`。
- `analysis_report.md`：脚本生成的中文报告（摘要、QC、方法与假设、逐条结果、多重比较、图表、限制边界、复现信息）。
- `verify.json`：13 项独立机检明细（13/13 通过）。
- `figures/`：4 张 SVG（组间抖动散点 + 均值 ±CI、配对斜率、相关散点 + OLS 线、残差-拟合）。

## 复现方式

```bash
OUT=./_selfcheck
python3 scripts/intake.py  --case examples/input/case.json --input-root examples/input --out "$OUT/result.json" --work-dir "$OUT/work" --out-dir "$OUT"
python3 scripts/qc.py      --case examples/input/case.json --work-dir "$OUT/work" --out-dir "$OUT" --result "$OUT/result.json"
python3 scripts/analyze.py --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --result "$OUT/result.json"
python3 scripts/report.py  --case examples/input/case.json --work-dir "$OUT/work" --out-dir "$OUT" --result "$OUT/result.json"
python3 scripts/verify.py  --result "$OUT/result.json" --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT"
```

每次运行的数字由数据与固定随机种子（bootstrap seed=20261225）决定；更换输入数据后结果随之变化，本目录产物不参与任何计算。

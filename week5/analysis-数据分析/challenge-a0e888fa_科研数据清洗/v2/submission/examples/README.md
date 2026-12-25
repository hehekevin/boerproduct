# examples（示意，非正式答案）

本目录只用于说明输入形态与产物结构，全部为合成数据，**不是**任何平台的正式答案或质量金标准。

- `input/case.json`：合成案例 `demo-clean-001` 的 case.json（内联数据字典：`浓度(ng/mL)` 目标单位 mg/L 且 QC 界 0–50；`温度` °C 界 0–40；主键 `sample_id`）。
- `input/sample.csv`：8 行合成实验室汇总表，故意包含 ND、`-999`、`<10`、真值 `0`、超界 `60000`、千分位 `"5,000"`、完全重复行与同编号不同取值的冲突行。
- `input/task.md`：合成清洗工单。
- `output/example-result.json`：以上输入按 SKILL.md 五步实跑得到的 `result.json`（`status=complete`、`verdict=PASS`）。
- `output/example-verify.json`：同次运行的 11 项机检结果（全过）。
- `output/example-change-ledger.jsonl`：同次运行的逐格变更台账（8 条，含 5 条单位换算 trace）。
- `output/example-quality-report.md`：同次运行由 `cleaned.json` 重算出的质量报告 Markdown。

复现：在包根目录执行 README.md「最小可运行自检清单」第 2 条，或直接按 SKILL.md 五步命令以 `examples/input` 作为 `/input`。

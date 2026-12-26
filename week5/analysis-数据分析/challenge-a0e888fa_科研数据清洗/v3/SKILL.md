---
name: sciclean-r1
description: 科研数据清洗与处理技能（sciclean-r1）：把数据字典、QC 规则与清洗工单先声明为 rules.json 再执行，逐格留痕（改前/改后/规则/依据），缺失不填补、重复按主键+条件指纹合并，产出 result.json + cleaned.csv + changelog.jsonl + pending_review.json，并带机检三元组与同输入消融证据。Use when the task asks to clean/tidy scientific tabular data given a data dictionary, QC rules and a cleaning work order (missing values, anomalies, duplicates, unit conversion, quality report, reproducible pipeline).
---

# sciclean-r1 — 科研数据清洗与处理（SKILL）

## 强制执行协议（最高优先级）
1. **第 0 步落骨架**：读完 `/input/case.json` 立刻运行 `skeleton`，写出含 output_contract 全字段 + case_id 的 `/app/output/result.json`；此后 result.json 必须存在且可解析。
2. **引擎优先**：清洗 / 去重 / 换算 / 机检一律交给 `scripts/clean_run.py`（纯标准库）；模型只做两件事——把数据字典与清洗工单翻译成 `rules.json`，以及复核 pending 例外。
3. **失败也交付**：所有脚本任何路径退出码恒 0，结论写进 JSON（verdict / problems / machine_checks）；修不了如实登记，绝不中断交付。
4. **不填补纪律**：缺失保持空缺只登记；不按均值 / 总体统计推断填补。
5. **预算保护**：模型请求超 40 次或 600 秒即停止，用现有产物收尾。

## 定位与约定
- 输入：`/input/case.json`（数据字典、逐指标单位/QC 规则、清洗工单、聚合表转录记录）；可选行数据 csv/tsv/json/jsonl，用 `--rows <路径>` 传入。
- 工作区 `/app/work`；产物 `/app/output`。
- 脚本定位（校验式命中，不写死路径）：
  `SK=/skills/weekly-skill/scripts; [ -f "$SK/clean_run.py" ] || SK=$(dirname "$(find /skills /app -name clean_run.py 2>/dev/null | head -1)")`
- `clean_run.py` 子命令：`skeleton | profile | run | check | evidence | selftest`（`--help` 打印用法）；`evidence_audit.py` 做全量引文回证审计。

## 五步流程

### Step 0 — 落骨架（必做，1 次调用）
```bash
python3 "$SK/clean_run.py" skeleton --case /input/case.json --outdir /app/output
```
写 `/app/output/result.json` 骨架（case_id、status、result、claims、uncertainties）。

### Step 1 — 画像 + 规则声明（1 次调用 + 1 次响应）
```bash
python3 "$SK/clean_run.py" profile --case /input/case.json --out /app/work/profile.json
```
- 看 profile 的列名、单位分布、缺失候选、疑似重复、疑似异常；
- 把数据字典与清洗工单**逐条**翻译成 `/app/work/rules.json`（模板见 `resources/rules-template.json`；每条带 rule_id、type、rationale 依据出处、on_fail）。不写规则文件时引擎自动推导并留痕（rules_source=auto_derived），但显式声明更贴合工单。

### Step 2 — 清洗执行（1 次调用）
```bash
python3 "$SK/clean_run.py" run --case /input/case.json --rules /app/work/rules.json --outdir /app/output
```
- 产出 `/app/output/result.json`（契约字段 + result 全量内嵌）、`cleaned.csv`、`changelog.jsonl`、`pending_review.json`。
- 案件带行数据文件时追加 `--rows <路径>`。

### Step 3 — 机检回写（1 次调用）
```bash
python3 "$SK/clean_run.py" check --result /app/output/result.json --case /input/case.json
```
- 把机检三元组逐条写入 `result.json.machine_checks`；`problems` 非空 ⇒ `all_pass=false`：按 problems 改 `rules.json`（或缺的规则）后重跑 Step 2 → Step 3；修不了如实交付。

### Step 4 — 证据审计（1 次调用，v3 增量）
```bash
python3 "$SK/evidence_audit.py" --result /app/output/result.json --case /input/case.json --input-root /input --out /app/work/evidence_audit.json
```
- 扫描 result.json 中**所有** quote（claims[].evidence 等任意嵌套）逐字回 `/input` 下全部文本材料（case.json 与 `--input-root /input` 扫到的 json/md/txt/csv 等）；`unverified` 非空则改回原文逐字或注明出处后重跑，直到为空；审计不替代 `check`。

### Step 5 — 可选消融对照（有预算再做，1 次调用）
```bash
python3 "$SK/clean_run.py" evidence --case /input/case.json --rules /app/work/rules.json --outdir /app/output/evidence
```
- 同输入多档双跑 + 三型污染注入，写 `/app/output/evidence/gain_evidence.json`。

## 输出 schema（result.json）
顶层：`case_id / status / result / claims / uncertainties`（+ case.json 的 output_contract 字段，若有则一个不缺）。
`result` 核心键：`engine, cleaned_table, changelog, pending_review, field_mapping, rules_applied, dedup_report, missing_report, anomalies, conflicts, summary, artifacts, check_standard, machine_checks, efficiency`。字段语义见 `resources/result-schema.md`。

## 异常处置
| 场景 | 处置 |
|---|---|
| 输入不可解析 | status=input_error，仍写 result.json |
| 无行数据 | status=insufficient_evidence，骨架齐全 |
| 规则缺失/损坏 | 自动推导档继续（rules_source=auto_derived） |
| 机检 FAIL | problems 照实嵌入、all_pass=false，修一轮重跑；修不了如实交付 |
| 脚本异常 / 参数误用 | 退出码恒 0，报告打印到 stdout，按 --help 补参数重跑 |

## 校验器会抓的错（clean_run.py check）
1. output_contract 字段、case_id、status 四级合法；2. changed_cells == changelog 条数、rows_out == 表行数；3. 行数守恒；4. 换算汇总守恒；5. 每条 convert 可复算；6. 每行 `__changes__` == 该行 changelog 条数；7. pending 非空 ⇒ human_review 非空；8. 闸门四态与 gate_note。

## 已知限制
- 科学冲突只登记不裁决；仿射 / 跨维度换算须显式系数；脏值是登记不是豁免（原值留在表中，由使用者决定排除）。
- `examples/` 为合成示意（虚构），非正式答案。

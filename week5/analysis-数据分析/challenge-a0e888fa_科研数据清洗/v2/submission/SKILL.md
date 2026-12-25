---
name: research-data-cleaner
description: 面向科研汇总数据表的可复核清洗技能。读取 /input 下的数据表（CSV/TSV/JSON/XLSX 等）与工单/字典规则，完成编码修复、单位换算、缺失与删失分类、日期与数值格式规范化、主键判重与逐列 QC 越界标记，输出清洗表、变更台账、质量报告与 11 项独立机检结果。全程不填补缺失值、不推断总体统计、不删行、不猜测单位或质控界，所有结论均可追溯到原始单元格。
---

# 科研数据清洗与处理（research-data-cleaner）

## 何时使用

运行期输入为 `/input/case.json`（含 `case_id`、输出契约字段定义，可能内联数据表、列规则、单位字典、主键声明），
同目录可能有 `task.md`、数据表（`.csv/.tsv/.txt/.xlsx/.json`）、字典或补充规则文件。
要求对科研汇总数据做**可复核的清洗**，并交付「分析结果 / 质量与复现证据 / 异常说明」三类内容。

## 四条硬纪律（任何步骤都不得违反）

1. **不填补**：缺失、删失、未检出、编码哨兵值一律保持缺失语义，写入 `value: null` 与 `missing_class`，禁止用均值/中位数/插值/前向填充。
2. **不推断**：只做确定性换算与格式规范化；不做总体统计推断、显著性检验或分布拟合；不做超出规则边界的修正。
3. **不删行**：重复行只标记 `duplicate_of` 与 `exact_duplicate` / `key_conflict` 标志，主键冲突同样只标记，`rows_deleted` 恒为 0。
4. **不猜测**：列单位、质控上下界、主键只能来自字典条目、表头/单元格单位字面、工单文本中的明确声明或 `--extra` 补充规则；缺什么就登记到 `gaps` 与 `uncertainties`，绝不凭常识补一个数。

## 运行环境

- 只有 `python3`（3.12 标准库），无第三方包、无网络、无 node。
- 工作目录 `/app/work`，产物目录 `/app/output`，模型预算 64 次请求 / 900 秒；脚本不调用模型。
- 本技能脚本位于 `scripts/`，定位方式（必须用校验式，禁止裸 `find | head`）：

```bash
SK=/skills/weekly-skill/scripts
[ -f "$SK/intake.py" ] || SK="$(dirname "$(find /skills /app -maxdepth 6 -type f -name intake.py 2>/dev/null | head -1)")"
[ -f "$SK/intake.py" ] && echo "OK $SK" || echo "MISSING"
```

## 执行流程（五步，按顺序）

所有命令都在 `/app/work` 下执行，单步失败不中断，继续跑完后续步骤；**任何情况下退出码为 0**，结论写在 `result.json` 里。

### Step 0 取证与建骨架 `intake.py`

```bash
python3 "$SK/intake.py" --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work --out-dir /app/output
```

- 先写骨架再干活：`case_id`、`status`、`result`、`claims`、`uncertainties`、`changelog` 以及输出契约要求的全部字段都会落盘。
- 扫描 `/input` 全部文件，记录 `sha256`、大小、编码探测与修复记录（BOM/UTF-16/GBK/乱码往返修复/CRLF/NUL 清理）。
- 解析 CSV/TSV（自动嗅探分隔符 `, \t ; |`）、纯标准库解析 `.xlsx`、抽取 `case.json` 等 JSON 中的内联表；写 `raw_snapshot.json`、`intake.json`、`texts.json`。
- 读完后查看 `/app/work/intake.json` 的 `tables[].columns`、`parse_warnings`、`files[]`，确认没有漏表（`.xls` 不解析、二进制文件只登记）。

### Step 1 规则归集 `rules.py`

```bash
python3 "$SK/rules.py" --intake /app/work/intake.json --case /input/case.json \
  --out /app/work/rules.json --result /app/output/result.json [--extra extra_rules.json]
```

- 逐表逐列确定：类型（numeric/date/text）、来源单位与目标单位（换算到统一目标单位）、质控界 `[min,max]`（按同量纲换算到目标单位）、缺失标记集合、主键列。
- 规则来源优先级：`--extra` > 字典条目（`case.json` 内或工单文本解析）> 表头/单元格单位字面 > 无（登记 gap）。
- 读 `/app/work/rules.json` 的 `tables[tid].columns[col]` 与 `gaps`：
  - 若工单中有明确但脚本没识别的单位/边界/哨兵/主键，可手写 `extra_rules.json`（键：`units`、`bounds`、`key_columns`、`missing_sentinels`、`missing_text`）后重跑 Step 1 与后续步骤；
  - 没把握的不要猜，保留为 gap。

### Step 2 确定性清洗 `clean.py`

```bash
python3 "$SK/clean.py" --intake /app/work/intake.json --rules /app/work/rules.json \
  --out-dir /app/output --work-dir /app/work --result /app/output/result.json
```

- 每个单元格经 `Decimal` 精确换算（单位、千分位、`×10^`、`±` 统计对、`1.2-3.4` 范围、`<`/`≤` 删失），所有改动写入 `/app/output/change_ledger.jsonl`，含 `original`、`new`、`rule_id`、`trace{factor,offset,orig_values,new_values}`。
- 缺失分类：`blank` / `coded_missing`（文本标记与 `-999` 类编码哨兵）/ `not_detected`（ND、未检出）/ `below_detection`（`<x`、`≤x`，保留前缀与检出限数值）。
- 输出每表 `cleaned_<tid>.csv`、`/app/work/cleaned.json`、`result.result.cleaning`。
- 资产生成后不要手工改 `cleaned.json` 或台账：任何人工改动都会使 Step 4 的台账一致性检查（V05）失败。

### Step 3 质量报告与声明 `report.py`

```bash
python3 "$SK/report.py" --intake /app/work/intake.json --rules /app/work/rules.json \
  --cleaned /app/work/cleaned.json --out-dir /app/output --result /app/output/result.json
```

- 只从 `cleaned.json` 重算所有数字，生成 `/app/output/quality_report.json` 与 `quality_report.md`（按表：行守恒、修正数、缺失/删失分布、QC 越界、重复与主键冲突、逐字段观测范围）。
- 同时写 `claims`（带 `locator` 与 `evidence`，可回查到报告字段）与 `uncertainties`（规则缺口、越界值、主键冲突、重复行、未解析日期、单位未定等）。
- 若发现工单要求报告额外指标（如特定字段的汇总口径），只能在报告之外以 uncertainty 说明，不要改数。

### Step 4 独立机检与定稿 `verify.py`

```bash
python3 "$SK/verify.py" --intake /app/work/intake.json --rules /app/work/rules.json \
  --cleaned /app/work/cleaned.json --out-dir /app/output --result /app/output/result.json
```

- 11 项检查独立重算：契约字段齐全、status 合法、行守恒、无填补、台账与单元格一一对应、换算复算、QC 标志一致、报告与清洗数一致、缺失分类合法（真值 0 不得判缺失）、来源哈希与快照、有数据表。
- `verdict=PASS` → `status=complete`；`FAIL` → `status=partial`（同时把失败项写入 `result.limits`）；输入不可用或未解析出表 → `failed`。

## 收尾自检（交付前逐条过）

1. `/app/output/result.json` 存在、可解析，含 `case_id`、`status`、`result`、`claims`、`uncertainties`、`changelog` 与契约要求字段。
2. `/app/output/verify.json` 的 `verdict` 为 `PASS`（或 `partial` 时 `limits` 有因有果）。
3. `quality_report.json` 的 `totals.rows_deleted == 0`，`imputation.performed == false`。
4. 每个 `uncertainties[]` 都有 `id`、`detail`、`action`、`where`；每个 `claims[]` 都有 `locator`。
5. 若 `intake` 显示有 `.xls`、二进制文件、无法识别的编码，确认已在 `files[].note` 或 `parse_notes` 说明。
6. 不在 `result.json` 中写任何未由脚本产出的数字或凭证。

## 失败与降级

- 脚本内部异常一律 `run_safe` 捕获并写入 `changelog`，进程退出码保持 0。
- `case.json` 不可读：`status=failed`，登记 `U-intake-main`，仍保留骨架文件。
- 无数据表（只有文本）：`V11` 失败 → `status=partial`，`uncertainties` 写明未解析出数据表；不编造表。
- 某列为全空或全为缺失标记：保持缺失，不加界、不推断类型为数值。

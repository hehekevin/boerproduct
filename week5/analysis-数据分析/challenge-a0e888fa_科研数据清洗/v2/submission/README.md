# research-data-cleaner — 科研数据清洗与处理 Skill

面向 Bohrium 产品赛「科研数据清洗与处理」（challenge-a0e888fa）的作者型 Skill 交付包。
评测器把本包安装到 `/skills/weekly-skill`，官方 Harness 在 3 个固定案例上运行；SKILL.md 是唯一操作说明，`scripts/` 是实际干活的确定性流水线（纯 Python 3 标准库、不调用模型）。

设计基线来自题面 `Organizer concrete cleaning revision2`：输入是**已发表聚合表的转录件 + 显式注入的存储/编码故障 + 数据字典 + 逐指标单位/QC 规则 + 显式清洗工单**，不是原始实验数据。因此本包把「**不填补缺失/无效源值、不推断总体统计、不删行、不猜单位或 QC 界**」写成 11 项逐条机检里的硬检查（V03/V04/V09 等），而不是只写在文档里。

## 一、依赖

- 运行期只需 `python3`（3.9+，标准库：`csv/json/decimal/zipfile/xml.etree/re/hashlib/argparse/os/sys`）。
- 零第三方包、零网络、零模型调用；不依赖 node、浏览器或系统命令。
- 跨平台：Linux 沙箱路径默认 `/input`、`/app/work`、`/app/output`（可用参数覆盖）；Windows 本机自测已通过。

## 二、安装与调用

评测器安装到 `/skills/weekly-skill` 后，按 `SKILL.md` 五条命令顺序执行即可；脚本定位使用校验式（`[ -f "$SK/intake.py" ] || SK=...`），不会串包。也可以在本包目录直接跑示例链：

```bash
DEMO=$(mktemp -d)
python3 scripts/intake.py --case examples/input/case.json --input-root examples/input --out "$DEMO/result.json" --work-dir "$DEMO/work" --out-dir "$DEMO/out"
python3 scripts/rules.py --intake "$DEMO/work/intake.json" --case examples/input/case.json --out "$DEMO/work/rules.json" --result "$DEMO/result.json"
python3 scripts/clean.py --intake "$DEMO/work/intake.json" --rules "$DEMO/work/rules.json" --out-dir "$DEMO/out" --work-dir "$DEMO/work" --result "$DEMO/result.json"
python3 scripts/report.py --intake "$DEMO/work/intake.json" --rules "$DEMO/work/rules.json" --cleaned "$DEMO/work/cleaned.json" --out-dir "$DEMO/out" --result "$DEMO/result.json"
python3 scripts/verify.py --intake "$DEMO/work/intake.json" --rules "$DEMO/work/rules.json" --cleaned "$DEMO/work/cleaned.json" --out-dir "$DEMO/out" --result "$DEMO/result.json"
```

## 三、输入与输出

**输入**（运行期 `/input`）：`case.json`（`case_id`、`output_contract`、可能内联数据表/`data_dictionary`/`field_rules`/`key_fields`）+ `task.md` + 数据表（`.csv/.tsv/.txt` 分隔文本、`.xlsx`、JSON 内联表）及其它说明文件。

**输出**（运行期 `/app/output`）：
- `result.json`：`case_id`、`status`、`result{inputs, rules, cleaning, quality_report, report, verification, limits}`、`claims[]`（每条带 `locator` 与 `evidence`）、`uncertainties[]`（每条 `id/topic/detail/action/where`）、`changelog[]`、`sources[]`、`artifacts[]`。
- `raw_snapshot.json`（原始表逐字快照）、`cleaned_t<NN>.csv` / `cleaned.csv`（`__row_id__` + 列 + `__flags__`）、`change_ledger.jsonl`（逐格变更 + 换算 `trace`）、`quality_report.json|md`、`verify.json`。
- 详见 `resources/result-schema.md`。

## 四、目标用户与场景

科研数据管理员、课题组数据助理、期刊/机构数据审查员：拿到已发表论文的补充汇总表（含编码乱码、单位混用、`-999`/`ND`/`<LOD`、重复录入、主键冲突、越界值），需要产出**可复核**的清洗表 + 变更台账 + 质量报告，交给统计人员下游分析。

## 五、验收方式

1. `verify.json` 的 `verdict == "PASS"`（11 项独立重算机检，见 `resources/result-schema.md` §5）。
2. `result.json` 含全部契约字段，`status == "complete"`；`claims` 每条有 `locator`；`uncertainties` 覆盖规则缺口、越界、冲突、重复。
3. 独立复核：任取台账一条换算，按 `trace` 的 `factor/offset` 手算 `orig*factor+offset == new`；任取报告一个计数，对照 `cleaned_<tid>.csv` 的 `__flags__` 逐条数。

## 六、FAQ

- **为什么不填补缺失值？** 题面明令「Do not infer population statistics or impute missing/invalid source values」。填补会改变源值语义，本包把 `imputation.performed` 恒为 `false` 并列入 V04 机检。
- **为什么不删重复行？** 删除不可逆、也改变行数。完全重复行标 `duplicate_of` 与 `exact_duplicate`；主键相同但取值不同标 `key_conflict`，交人工确认（V03 行守恒机检保证 `rows_out == rows_in`）。
- **表头没写单位、字典也没有怎么办？** 不猜。登记 gap `unit_missing` → `uncertainties`，该列只做数值格式归一；可在 `--extra` 里按工单原文补充后重跑。
- **`-999` 和真值 0 怎么区分？** 编码哨兵只来自字典/工单/extra 声明的列表（默认 `-999/-9999/-999.0`）；原始 `"0"/"0.0"/"0.00"` 绝不判缺失（V09 机检）。
- **工单说「按某规则」，脚本没识别出来？** 读 `rules.json` 的 `gaps` 与 `uncertainties`，把工单原文写进 `extra_rules.json`（模板 `resources/extra-rules.template.json`）后重跑 rules/clean/report/verify。

## 七、限制（诚实边界）

- `.xls`（旧二进制）不解析，只登记 `legacy_xls_binary_not_parsed:convert_to_xlsx_or_csv`；`.pdf/.png/.docx/.zip/.db` 等二进制只登记 sha256、不解析。
- 日期只识别 `YYYY-M-D`、`YYYY/M/D`、`YYYY.M.D`、`YYYY年M月D日`；`DD/MM/YYYY` 等有歧义形态保持原文并打 `date_unparsed`。
- 单位表为常见科研单位（质量浓度/质量/体积/长度/时间/压力/能量/温度/%），非表内单位记 `unit_unknown` 不换算。
- 单表最多保留 20,000 行（超出有 warning），单文件数据文本上限 5,000,000 字符（超出记 `text_truncated_at_...`）。
- 不做统计推断、显著性检验、插值或分布拟合——这是题面纪律，不是缺陷。

## 八、失败处理

- 每个脚本入口 `run_safe` 吞异常，**退出码恒 0**；结论写在 `result.json` / `verify.json`。
- `case.json` 不可读 → `status=failed` + `U-intake-main`，骨架文件仍落盘。
- 没有解析出数据表 → V11 失败 → `status=partial`、`limits` 写明原因、`uncertainties` 写「未解析出数据表」、报告数字全为 0，不编造。
- 单个脚本失败不阻断后续步骤（每步都从已落盘的 JSON 读取，缺文件按默认值继续并如实降级）。

## 九、复用与扩展

- 新单位：在 `scripts/rules.py` 的 `UNITS_LOWER` / `UNITS_CASE` 增加一行 `(family, canonical_symbol, factor_to_canonical, offset_to_canonical)`。
- 新字段规则无需改代码：在 `case.json` 的 `data_dictionary`/`field_rules` 或 `extra_rules.json` 里声明 `unit/min/max/range/aliases`。
- 其他领域（环境监测、临床汇总表）只需替换字典与工单，同一套 5 步流水线与 11 项机检可直接复用。

## 十、版本

- `research-data-cleaner r2`（2026-12，week5 v2 重写）：五步流水线 `intake → rules → clean → report → verify`，6 个脚本（含共用 `common.py`），11 项机检，SKILL.md ≤120 行。
- 相对 v1：删除错配的通用模板（`build_skeleton/severity_rubric/findings/report`）与未调用的 2,259 行死代码，真引擎直接驱动全流程；新增 SUBMISSION.md、可复现示例与本地 5 用例自测（129 条断言）。

## 最小可运行自检清单（逐条实测 exit 0）

```bash
# 1) 语法编译（全部脚本）
python3 -m py_compile scripts/*.py && echo OK-1
# 2) 示例链五步：最后应打印 "verdict": "PASS"
DEMO=$(mktemp -d) && python3 scripts/intake.py --case examples/input/case.json --input-root examples/input --out "$DEMO/result.json" --work-dir "$DEMO/work" --out-dir "$DEMO/out" >/dev/null && python3 scripts/rules.py --intake "$DEMO/work/intake.json" --case examples/input/case.json --out "$DEMO/work/rules.json" --result "$DEMO/result.json" >/dev/null && python3 scripts/clean.py --intake "$DEMO/work/intake.json" --rules "$DEMO/work/rules.json" --out-dir "$DEMO/out" --work-dir "$DEMO/work" --result "$DEMO/result.json" >/dev/null && python3 scripts/report.py --intake "$DEMO/work/intake.json" --rules "$DEMO/work/rules.json" --cleaned "$DEMO/work/cleaned.json" --out-dir "$DEMO/out" --result "$DEMO/result.json" >/dev/null && python3 scripts/verify.py --intake "$DEMO/work/intake.json" --rules "$DEMO/work/rules.json" --cleaned "$DEMO/work/cleaned.json" --out-dir "$DEMO/out" --result "$DEMO/result.json" | grep -o '"verdict": "PASS"' && echo OK-2
# 3) 负例：无 case.json 时五步退出码全 0 且 status=failed
N=$(mktemp -d) && mkdir -p "$N/in" "$N/work" "$N/out" && echo "only note" > "$N/in/readme.txt" && python3 scripts/intake.py --case "$N/in/case.json" --input-root "$N/in" --out "$N/out/result.json" --work-dir "$N/work" --out-dir "$N/out" >/dev/null && python3 scripts/rules.py --intake "$N/work/intake.json" --case "$N/in/case.json" --out "$N/work/rules.json" --result "$N/out/result.json" >/dev/null && python3 scripts/clean.py --intake "$N/work/intake.json" --rules "$N/work/rules.json" --out-dir "$N/out" --work-dir "$N/work" --result "$N/out/result.json" >/dev/null && python3 scripts/report.py --intake "$N/work/intake.json" --rules "$N/work/rules.json" --cleaned "$N/work/cleaned.json" --out-dir "$N/out" --result "$N/out/result.json" >/dev/null && python3 scripts/verify.py --intake "$N/work/intake.json" --rules "$N/work/rules.json" --cleaned "$N/work/cleaned.json" --out-dir "$N/out" --result "$N/out/result.json" >/dev/null && python3 -c "import json,sys; d=json.load(open(sys.argv[1],encoding='utf-8')); assert d['status']=='failed' and any(u['id']=='U-intake-main' for u in d['uncertainties']); print('OK-3')" "$N/out/result.json"
# 4) 资源上限：文件数/总量/禁用后缀/sha256 清单
python3 -c "import os; fs=[os.path.join(r,f) for r,_,n in os.walk('.') for f in n if '__pycache__' not in r]; bad=[f for f in fs if os.path.splitext(f)[1].lower() in {'.pdf','.docx','.pptx','.xlsx','.png','.jpg','.zip','.pyc'}]; tot=sum(os.path.getsize(f) for f in fs); assert len(fs)<=50 and tot<=2*1024*1024 and not bad and all(os.path.getsize(f)<=500*1024 for f in fs); print('OK-4 files=%d total=%d' % (len(fs), tot))"
```

实测结果（本机 Python 3.13，Windows Git Bash）：`OK-1`、`"verdict": "PASS"` + `OK-2`、`OK-3`、`OK-4 files=21 total=...`（以实际运行输出为准）。

## 文件清单

```
SKILL.md                        操作说明（≤120 行，含 name/description frontmatter）
README.md                       本文件（生态十项 + 自检清单）
SUBMISSION.md                   好任务 / 好作品 / 好效果
worklog.md                      构建与验证记录
GITHUB_URL.txt                  归档地址
scripts/common.py               共用工具（JSON 读写/sha256/契约字段/防异常退出）
scripts/intake.py               Step0 取证、编码修复、表解析、原始快照、骨架落盘
scripts/rules.py                Step1 列规则归集（单位/QC 界/缺失标记/主键），缺口登记
scripts/clean.py                Step2 确定性清洗 + 变更台账
scripts/report.py               Step3 质量报告 + claims + uncertainties（只从 cleaned.json 重算）
scripts/verify.py               Step4 11 项独立机检 + 定稿 status
resources/result-schema.md      result.json 结构、规则号、机检项
resources/extra-rules.template.json  工单补充规则模板
examples/input/*                合成示例输入（示意，非正式答案）
examples/output/*               示例输入实际跑出的产物（示意，非正式答案）
```

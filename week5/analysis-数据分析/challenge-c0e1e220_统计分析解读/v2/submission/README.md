# stat-analysis-interpreter（统计分析与结果解读）— README

纯 Python 3 标准库的可复核统计分析技能：无损清洗 → 假设驱动的检验选择 → 效应量与区间 → 中文解读与 SVG 图表 → 13 项独立机检。
面向 `/input/case.json` + 数据表（CSV/TSV/TXT/XLSX/SQLite/JSON 内联表）的固定案例运行方式，`SKILL.md` ≤120 行，7 个脚本。

## 生态十项

1. **依赖**：仅 `python3`（3.12+ 标准库：`math/statistics/json/csv/sqlite3/zipfile/xml/random/re` 等）；零第三方包、零网络、零 node。若环境恰好装有 scipy，只在 `analyze` 对拍（V14）与 Shapiro-Wilk 首选时使用，缺失时自动走 D'Agostino-Pearson 与内置实现。
2. **安装**：把 `submission/` 放到 `/skills/weekly-skill`（评测器默认落点）；无需 pip、无需编译。脚本定位用校验式（`[ -f "$SK/intake.py" ]`），找不到时回退 `find` 第一命中并校验。
3. **输入输出**：输入 `/input/case.json`、`task.md`、数据文件（可含 `.sqlite/.db` 与 `sql` 查询）；输出 `/app/output/result.json`（顶层契约字段全部填充 + `result` 明细 + `claims/uncertainties/changelog/sources/artifacts`）、`verify.json`、`analysis_report.md`、`cleaned_<tid>.csv`、`figures/*.svg`、`query_results.json`（有 SQL 时）、`db_schema.json`/`queries.sql`（有 SQLite 时）、`raw_snapshot.json`。中间件 `/app/work/{intake,parsed,texts,qc,qc_full}.json`。
4. **目标用户**：需要把统计数据「算对、说清、可复核」的研究/分析人员，以及不改一行代码就要拿到审计轨迹的评审者。适用描述统计、2 组/多组比较、配对、相关、OLS、列联表与只读 SQL 汇总。
5. **验收**：`verify.py` 13 项机检（V01–V13，有 scipy 时加 V14 对拍）；`verdict=PASS` 且 `status=complete` 为交付标准。关键判据：输出契约字段非空、描述统计与检验从 `raw_snapshot.json` 独立复算一致（相对容差 2e-4）、CI 与显著性一致、效应量可复算、清洗行数守恒且无填补、解读数字可溯源、多重比较完整。
6. **FAQ**
   - 为什么我的数据没被识别成表？→ 看 `intake.json` 的 `files[].role/note` 与 `parse_warnings`；`.xls`（旧二进制）不支持，请转 `.xlsx/.csv` 或 `--extra-table`。
   - 为什么选了 Mann-Whitney 而不是 t 检验？→ 看该分析 `assumptions.normality` 与 `method_selection.reasons`（正态被拒绝或无法检验）。小样本（n<8 且无 scipy）无法做正态性检验时按保守原则走秩检验并登记 uncertainty。
   - 重复行/异常值为什么没删？→ 设计如此：只打标，主分析保留全部行，另在 `sensitivity` 给出「去重后」「剔除异常值后」重算口径。
   - `output_contract` 里有我不认识的字段名？→ `report.py` 会回退为通用汇总并注明；完整结构始终在 `result` 里，可在 `resources/result-schema.md` 查对应键。
   - 有 SQLite 但查询失败？→ 检查 `result.queries.executed[].error`；只有 `SELECT/WITH` 且不含写关键字才会执行，只读 URI 打开。
   - 显著性水平不是 0.05？→ 在 `case.json` 写 `alpha` 或 `significance_level`；`analyze.py --alpha` 可显式覆盖。
7. **限制**：纯标准库实现，未覆盖生存分析/删失数据、混合效应/重复测量 ANOVA、时间序列、因果推断（倾向评分/工具变量）、复杂抽样加权；正态性检验为 D'Agostino-Pearson（n≥8），样本更小时仅能判定「无法检验」；bootstrap 为确定性百分位法（B=600，seed=20261225）；回归未做正式同方差检验与 VIF；卡方期望频数过小时仅告警并优先给 2×2 Fisher；XLSX 解析覆盖常见 OOXML 单元格形式，不处理宏与图表对象。
8. **失败处理**：全部脚本入口 `run_safe`，异常/参数错误一律 exit 0；`case.json` 不可读→`status=failed` + `U-intake-main` 且继续解析数据；无表→`U-analyze-notables`、`status=partial`；单个分析失败只影响该条（`status=error/insufficient_data`），其余照常输出并在 `uncertainties` 登记；`verify` 失败如实写 `U-verify-fail` 并把失败项留档，不伪造成通过。
9. **复用**：`statlib.py` 可独立导入做分布/检验计算（`python3 scripts/statlib.py` 自带数值自检）；`qc.py` 的清洗规则与 `profile_column` 可复用于其他数据质量任务；`verify.py` 的独立复算思路可移植到任何需要「产出可复核」的流水线；`examples/` 提供最小复现命令。
10. **版本**：v2（week5，2026-12-25），由 v1（通用 5 方面审稿模板、无任何统计计算、attempt 141357 得 64.0）推倒重写：新 SKILL + 7 个新脚本，加入纯标准库统计内核、无损清洗、假设驱动方法选择、效应量/CI/敏感性、SVG 图表、契约字段映射与 13 项机检。Python 3.13 本地实测；仅依赖标准库 API，3.12 兼容。

## 最小自检清单（逐条实测 exit 0）

以下 4 条在本机 Git Bash（Python 3.13，Windows）实测通过，结果分别为 `OK-1`、`OK-2`、`OK-3`、`OK-4`：

```bash
# OK-1：语法检查（7 个脚本全部编译通过）
python3 -m py_compile scripts/*.py && echo OK-1

# OK-2：统计内核数值自检（分位数/分布函数/精确 MWU-Wilcoxon 对拍）
python3 scripts/statlib.py >/dev/null && echo OK-2

# OK-3：示例输入五步全链 → 机检 verdict=PASS
OUT=./_selfcheck && rm -rf "$OUT" && mkdir -p "$OUT"
python3 scripts/intake.py  --case examples/input/case.json --input-root examples/input --out "$OUT/result.json" --work-dir "$OUT/work" --out-dir "$OUT"
python3 scripts/qc.py      --case examples/input/case.json --work-dir "$OUT/work" --out-dir "$OUT" --result "$OUT/result.json"
python3 scripts/analyze.py --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT" --result "$OUT/result.json"
python3 scripts/report.py  --case examples/input/case.json --work-dir "$OUT/work" --out-dir "$OUT" --result "$OUT/result.json"
python3 scripts/verify.py  --result "$OUT/result.json" --case examples/input/case.json --input-root examples/input --work-dir "$OUT/work" --out-dir "$OUT"
python3 -c "import json;v=json.load(open('$OUT/verify.json',encoding='utf-8'));assert v['verdict']=='PASS' and v['n_passed']==v['n_checks'];print('OK-3',v['n_passed'],'/',v['n_checks'])"

# OK-4：契约字段齐全（示例产物 12 个契约字段均非 null）
python3 -c "import json;r=json.load(open('examples/output/example-result.json',encoding='utf-8'));ks=['case_id','status','cleaned_data','descriptive_statistics','statistical_tests','effect_sizes','confidence_intervals','interpretation','charts','data_quality','claims','uncertainties'];assert all(r[k] is not None for k in ks);print('OK-4',len(ks),'fields')"
```

## 目录

```
submission/
├── SKILL.md                      # 主技能说明（111 行）
├── README.md                     # 本文件（生态十项 + 自检清单）
├── SUBMISSION.md                 # 好任务 / 好作品 / 好效果
├── worklog.md                    # 变更记录与实测数字
├── GITHUB_URL.txt                # 归档链接
├── scripts/                      # 7 个纯标准库脚本
│   ├── common.py                 # 骨架/契约字段/sha256/run_safe
│   ├── statlib.py                # 统计内核（分布、检验、效应量、bootstrap、OLS）
│   ├── intake.py                 # Step0 取证与建骨架（CSV/XLSX/SQLite/内联表）
│   ├── qc.py                     # Step1 无损清洗与 QC（C01–C06）
│   ├── analyze.py                # Step2 计划、假设检验、效应量、敏感性、SQL 只读查询
│   ├── report.py                 # Step3 解读、SVG 图表、报告、claims、契约字段映射
│   └── verify.py                 # Step4 13 项独立机检与定稿
├── resources/
│   ├── result-schema.md          # 结果结构、方法规则、清洗规则号、机检明细
│   └── extra-rules.template.json # 补充表/首选分析/字典模板（可选）
└── examples/
    ├── README.md
    ├── input/{bp_study.csv,case.json,task.md}
    └── output/{example-result.json,verify.json,analysis_report.md,figures/*.svg}
```

## 实测摘要（本地合成夹具，Python 3.13 / Windows）

- `_meta/selftest.py`：5 个场景、35 条断言全部通过——临床 CSV 全链（组间/配对/相关/回归 + 缺失/重复/异常）、正态三组 ANOVA + 卡方 + SQLite 只读查询与写 SQL 拒绝、配对 t + Welch t、空输入/极小样本/坏参数降级（exit 0 且落 JSON）、3000 行 × 5 列性能（端到端 4.6 秒，`verdict=PASS`）。
- 示例链：五步退出码全 0，`verify=13/13 PASS`，`status=complete`。
- 硬指标：`SKILL.md` 111 行（≤120）；脚本 7 个（≤8）；包内均为 UTF-8 文本文件，无二进制文档、无凭证、无 symlink。

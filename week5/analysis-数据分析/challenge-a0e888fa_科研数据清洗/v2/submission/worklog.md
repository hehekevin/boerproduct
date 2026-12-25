# worklog — challenge-a0e888fa 科研数据清洗与处理（research-data-cleaner r2）

## v2 重写（week5，2026-12-25）

- 起点：复核 v1（attempt 141356）与题面修订版（Organizer concrete cleaning revision2）。确认 v1 病根：SKILL 是通用模板（`build_skeleton → severity_rubric → findings → report → verify_check`，frontmatter `name` 是哈希），2,259 行真实清洗引擎 `clean_run.py` 没有被 SKILL 调用（死代码）；缺 `SUBMISSION.md`；无 `--extra` 补规则通道，字典/工单规则与真实数据列对不齐时只能硬编码；单位换算把字典单位同时当来源和目标（同单位时恒等，永远不会换算）。
- 决定：按 A 方案推倒重写——新 SKILL、新脚本（纯标准库、`python3`、退出码恒 0、失败也写 `result.json`），旧 v1 原样保留不动。
- 新建 `scripts/common.py`：JSON 原子写、sha256、契约字段抽取（`output_contract.fields/required_fields/keys/properties` 四种写法）、骨架、changelog、`run_safe`（异常也 exit 0）。
- 新建 `scripts/intake.py`：编码探测与修复（UTF-16 BOM / UTF-8 BOM / UTF-8 / GB18030 / Big5 / CP1252 / Latin-1；乱码按 Latin-1/CP1252 往返修复；NUL 清除；CRLF/CR 归一）、分隔符嗅探、`looks_like_header`、重名列去重、纯标准库 `.xlsx`（zip+XML，inlineStr/sharedStrings 都支持）、`case.json` 内联表抽取、每文件 sha256 与角色登记、`raw_snapshot.json`、`texts.json`。
- 新建 `scripts/rules.py`：单位表（质量浓度/质量/体积/长度/时间/压力/能量/温度/% 共 70+ 符号，支持 μ/µ→u、上下标 `L⁻¹`、中文单位名）、表头单位解析（括号/中文后缀/尾部 token）、字典与字段规则递归抽取（`dictionary/data_dictionary/field_rules/...`）、工单文本保守线索（`范围 a~b`、`单位`、`缺失 -999`、`主键`）、默认缺失标记、主键三级判定（声明 → id 类列名 → 全列）。
- 新建 `scripts/clean.py`：`Decimal` 精确换算 + `trace`；缺失四分类；删失值保留前缀并换算；`±` 统计对；`1.2-3.4` 范围；日期归一；千分位/全角负号/`×10^`；按主键判重只标不删；QC 越界只标不改；真值 0 打 `zero_value`；逐格变更写 `change_ledger.jsonl`；每表 `cleaned_<tid>.csv`（单表另写 `cleaned.csv`）。
- 新建 `scripts/report.py`：只从 `cleaned.json` 重算，写 `quality_report.json|md`；`claims` 带 `locator/evidence`；`uncertainties` 8 类（规则缺口/越界/主键冲突/完全重复/日期歧义/单位未定/数值列非数值/未解析出表）。
- 新建 `scripts/verify.py`：11 项独立重算机检 V01–V11，`verdict` 定稿 `status` 与 `limits`，写 `verify.json`。
- 重写 `SKILL.md`（≤120 行）：四条硬纪律（不填补/不推断/不删行/不猜测）、校验式脚本定位、五步命令与读产物指引、收尾自检 6 条、失败与降级。
- 新建 `resources/result-schema.md`（result.json 结构、9 个规则号、7 种变更 kind、11 项机检明细）与 `resources/extra-rules.template.json`。
- 新建 `examples/input/{case.json,task.md,sample.csv}`（合成 8 行，标注「示意，非正式答案」），实跑五步产出 `examples/output/{example-result.json,example-change-ledger.jsonl,example-quality-report.md,example-verify.json}`。
- 新建 `README.md`（生态十项 + 4 条实测 exit 0 的最小自检清单）、`SUBMISSION.md`（好任务/好作品/好效果）与本文件。

### 自测发现并修复的 9 个真实缺陷（都在提交前）

1. `intake.scan_files` 只把 `.md/.json/.txt` 等放进文本解析分支，`.csv/.tsv` 落到 `other` → CSV 根本没被解析成表（首轮自测 3 表只出 2 表）。
2. `rules` 把字典单位同时设成来源和目标，表头 `ng/mL` + 字典 `mg/L` 时不做换算 → 改为「字典单位=目标，表头同量纲单位=来源」，并把 `unit_basis` 记为 `dictionary_target+header_source`。
3. 工单文本里的界（`温度范围 0~40`）因字典已有同名字段而被整条丢弃 → 改为文本界也入条目表，匹配时按列名合并（字典出单位/别名，文本出上下限）。
4. `clean._trace` 的 `from_unit/to_unit` 写的是家族规范符号，换算 trace 里源单位显示成 `mg/L` → 改用原始单位字面量（`ng/mL` → `mg/L`）。
5. `decode_bytes` 的 UTF-8 BOM 分支提前 return，跳过了乱码往返修复 → 合并进主流程（BOM 只记 fault，继续走 moji 修复）。
6. `verify` 的 V02 在定稿 `status` 之前检查，导致 `in_progress` 永远 FAIL、PASS 也变 partial → 改为先算其余 10 项、再定稿 status 并插入 V02。
7. `verify` 在 `case.json` 非法（status=failed）但数据表可解析时会把 status 升级成 complete → `failed` 不再被升级。
8. `rules.infer_type` 把 NA/ND/<LOD 计入分母，缺失率高的数值列被误判成 text → 缺失类样本不计入分母（哨兵 `-999` 仍算数值形态）。
9. `intake` 对所有文本统一 16,000 字符截断，3,000 行 CSV 只解析出 432 行 → 数据表类上限提到 5,000,000 字符并记录 `text_truncated_at_...`；另新增「多表时不写含义不明的 `cleaned.csv`」。

### 本地实测数字

- `python3 -m py_compile scripts/*.py` 全过；6 个脚本、`SKILL.md` 行数见 `week5/build/challenge-a0e888fa/v2/_meta/selftest.py` 与 precheck 输出。
- `_meta/selftest.py`：5 个场景（case1 正常三表 / case2 `--extra` / case3 BOM+分号+乱码+二进制 / negA 无 case / negB 无表 / negC 非法 case）、**129 条断言 0 失败**。
- 3,000 行 × 7 列性能：全链路 6.6 s，`verdict=PASS`，`rows_in=rows_out=3000`，`rows_deleted=0`。
- 示例链：五步退出码全 0，`verdict=PASS`，`status=complete`，8 行 8 出，修正 8 格，越界 1，重复 1，主键冲突 2 行。
- 负例：无 case → exit 0 + `failed` + `U-intake-main`；无表 → exit 0 + `partial` + `limits`；非法 case → exit 0 + `failed`。
- README 自检清单 4 条在本机 Git Bash 实测：`OK-1`、`"verdict": "PASS"`+`OK-2`、`OK-3`、`OK-4`。
- `pre_submit_check.py --require-submission-md yes --max-skill-lines 120`：`ok=true errors=[]`（见 `_meta/_precheck.json`）。

### 待回填

- 归档：`boerproduct/week5/analysis-数据分析/challenge-a0e888fa_科研数据清洗/v2/{submission,challenge.json,trace.jsonl}` + HTTPS push。
- 平台提交：待用户确认后以主账号 xingyao（674660）提交一次，回执 attempt 填此处于下。

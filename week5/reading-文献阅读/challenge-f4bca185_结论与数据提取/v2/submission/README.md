# clean2table-r4 — 文献数据清洗与标准化 Skill（README）

对应赛题：第5期 文献阅读「结论与数据提取 / 文献数据清洗与标准化」（challenge-f4bca185）。
第5期 v2 包：在第4期 r3（72.0 分，attempt 141377，2026-12-04）基础上补齐**机械校验器 C1–C14 + 退出码恒 0 + 增益对照探针**，
不改变清洗引擎的换算/归一/去重语义（v3 的「追得回 / 换得准」机制全部保留）。

## 1. 文件清单（15 个文本文件，约 0.19 MB）

| 文件 | 作用 |
|------|------|
| `SKILL.md` | Skill 本体（130 行）：8 条强制协议 + 五步主流程 + 输出 schema + C1–C14 校验表 + 异常处置表 + 限制维护 |
| `SUBMISSION.md` | 本次作品说明：好任务 / 好作品 / 好效果（含本地实测与诚实边界） |
| `README.md` | 本文件：使用说明、实测数字、v1→v2 对照、生态十项、FAQ |
| `worklog.md` | 构建记录（`- ` 行由 gen-trace 读取生成 trace.jsonl） |
| `scripts/clean_run.py` | 清洗引擎 + 机械校验器：`skeleton / profile / run / check`，零第三方依赖，**任何路径退出码恒 0** |
| `scripts/gain_probe.py` | 增益对照探针：同输入机制消融（`--ablate all`）+ 17 类污染注入 + 7 项边界，写 `gain_evidence` |
| `resources/rules-template.json` | 六类编号规则模板（FM/UC/SN/MM/AF/DD）+ 字段字典 + conflict_policy |
| `resources/units-table.md` | 单位换算表：SI 前缀、线性换算、trace 字段说明与复核式、不猜边界 |
| `resources/result-template.json` | `result.json` 占位符模板（含 `verification` / `gain_evidence` 之外的全部 schema 键） |
| `resources/checklist.md` | 交付前自检清单：A 机械 C1–C14 / B 流程语义 / C 最小运行清单 |
| `examples/example-case.json` | 合成示意输入（6 行，7 类清洗情形） |
| `examples/example-rules.json` | 示意规则（模板实例化 + FM04） |
| `examples/example-result.json` | 实际运行产出的示意结果（含 verification 与 gain_evidence） |
| `examples/README.md` | 示意夹具说明与复现命令 |
| `GITHUB_URL.txt` | 第一行 GitHub 公开链接（未登录可打开），第二行本提交目录相对路径 |

## 2. 快速开始（平台约定路径；退出码均 0，结论看 verdict）

```bash
# 第2步 落骨架（保证任意时刻 result.json 存在且可解析）
python3 /skills/weekly-skill/scripts/clean_run.py skeleton --case /input/case.json --outdir /app/output
# 第3步 画像（看真实列名/单位/疑似重复）
python3 /skills/weekly-skill/scripts/clean_run.py profile --case /input/case.json --out /app/work/profile.json
# 据 profile 实例化 /app/work/rules.json（参照 resources/rules-template.json 与 examples/example-rules.json）
# 第4步 跑清洗
python3 /skills/weekly-skill/scripts/clean_run.py run --case /input/case.json --rules /app/work/rules.json --outdir /app/output
# 第5步 机械校验 + 回写 verification
python3 /skills/weekly-skill/scripts/clean_run.py check --result /app/output/result.json --case /input/case.json --emit-into --out /app/work/check.json
# 可选（预算 ≥40%）：增益探针，回写 gain_evidence
python3 /skills/weekly-skill/scripts/gain_probe.py --result /app/output/result.json --case /input/case.json --emit-into --out /app/work/gain.json
```

`check` 选项：`--out <json>` 写校验报告；`--emit-into` 把 `verification` 写回 result.json；`--ablate all` 关闭
C7/C10/C11/C13/C14（消融臂，供增益对照）；`--strict-exit` 可选恢复"verdict=fail 时退出 1"的旧语义（默认恒 0）。
换一批表/换列名：只改 `rules.json` 的 condition 与字段字典即可重跑；规则按 `(priority, rule_id)` 稳定排序，重复运行结果一致。

## 3. 输入 / 输出 / 适用条件

- **输入**：`/input/case.json`（`output_contract` + 抽取记录行：row_id、来源、字段名/值/单位、条件上下文）、`task.md`、`/input` 附带的单位/数字规则文件（若有）。
- **输出**：`/app/output/result.json`（契约五字段 + `result` 全产物 + `verification` + `gain_evidence`）+ 辅助 `cleaned.csv / changelog.jsonl / pending_review.json`。
- **适用**：一批抽取记录的字段规范化、单位换算、同义归一、缺失/异常、去重、冲突登记、台账导出；Python ≥3.8 标准库，无网络、无第三方依赖。
- **不适用**：科学冲突裁决（只登记不裁决）；跨维度换算（质量↔摩尔）；未在规则里声明的近似换算（ppm↔mg/L 须显式给系数并标注"近似"）。

## 4. 本机实测数字（在 `submission/` 内执行，全部为示意夹具，非正式案例成绩）

| 步骤 | 实测输出 |
|------|----------|
| `skeleton --case examples/example-case.json --outdir <tmp>` | 写出 `result.json`（键 case_id,status,result,claims,uncertainties），status=partial，退出 0 |
| `profile --case examples/example-case.json --out <tmp>` | `rows=6 cols=6 shape=wide(每行一条记录)`，列 row_id,source,adsorbate,field_name,cap_ug_g,condition |
| `run --case examples/example-case.json --rules examples/example-rules.json --outdir <tmp>` | `status=answered rows_in=6 rows_out=5 changed=15 merged=1 pending=2 dirty=1`，退出 0 |
| `check --result examples/example-result.json --case examples/example-case.json` | `PASS verdict=pass`：C1–C14 全 applied、14/14 通过；五闸门全 enforced；退出 0 |
| `check ... --ablate all` | `verdict=pass` 但 `checks_applied=9/14`（C7/C10/C11/C13/C14 关闭），`trace_recompute/dirty_registration/claims_backtrace=skipped_ablation`、`ledger_consistency=partial`；退出 0 |
| `gain_probe.py --selftest` | `verdict=pass`：污染 **full 17/17 vs 消融臂 10/17**（漏检 7 类 = C7×2、C10×1、C11×1、C13×2、C14×1）；边界 **7/7**；退出 0 |
| `gain_probe.py --result ... --emit-into` | 交付消融 `checks_applied 14 vs 9`（Δ5）、`gates_enforced 5 vs 1`（Δ4）；写回 `gain_evidence` |
| 退出码专项 | 坏结果默认 `exit=0`（verdict=fail）、`--strict-exit exit=1`、缺参数/未知子命令 `exit=0`；空表 case → `status=insufficient_evidence` 且 exit 0；坏 JSON → `status=input_error` 且 exit 0 |

示意运行结果摘要（`examples/example-result.json`）：r1/r2 换算+归一后合并（r2→r1）；r3 `12 xyz` 脏值登记 P0001；r4 区间 `3.1-4.4 mg/L → 0.0031–0.0044 g/L`；r5 同键异值 0.25 vs 0.41 mg/g → conflicts 1 条不合并；r6 `ND` → 空缺 missing 1。

## 5. v1 → v2 改动对照（r3 → r4 引擎）

| 维度 | v1（r3，72.0） | v2（r4，本包） |
|------|----------------|----------------|
| 退出码 | `do_check` 内容 FAIL `return 1`，`do_run` 失败分支 `return 1`，`main` 异常 `return 2`，argparse 错误 exit 2 | **任何路径恒 0**（`main` 捕获 `SystemExit`，`parse_known_args` 容错）；仅 `check --strict-exit` 可选返回 1 |
| 校验 | 散点式 print + return 1，无逐项记录、无机器可读报告 | **C1–C14** 逐项 `{id,item,expected,applied,match,note}`；`--out` 写 JSON；`--emit-into` 写 `result.json.verification`（含 verdict/gates/counts/problems） |
| 换算 trace | 只查 `trace` 是否存在且有 value_out/ends | **C7 真复算**：标量 `round(value_in*net_factor 或 rule_factor+offset, precision)==value_final==new`；区间 `ends` 双端各自复算；改坏中间值即 FAIL |
| 台账一致性 | 只查 `__changes__` 条数与 ledger 归属 | 增 **C14**：ledger 的 kind/original/new/rule_id 与对应 changelog 条目逐字段相等、挂对字段、非 merge 变更必须有 ledger |
| 待确认闭环 | 只查 `pending_review` 非空 ⇒ `human_review` 非空 | **C10**：每个 `pending_id` 必须在 `human_review` 中可定位 |
| 脏值登记 | 只查 pending 为 unknown_unit* 需在 dirty_values | **C11**：dirty_values 条数 == summary.dirty_values == summary.unknown_units；unknown_unit/unknown_unit_or_format/field_collision/suspected_duplicate 四类 pending 全部同号登记；每条 5 字段齐全 |
| claims 追溯 | 只查字段与 kind 枚举 | **C13**：source_id 必须指向已有 row/rule/change；location 指针（changelog:/rows:/uncertainties.dirty_values[]）必须可解析；evidence 非空 |
| 失败交付 | 异常分支 doc 不保证含契约键 | 失败分支补 `cleaned_table/changelog/pending_review/summary` 与 DEFAULT_CONTRACT 键，`status=input_error/partial` 仍可被 C1 校验通过契约项 |
| 增益层 | 无（仅文字说明自测） | 新增 `gain_probe.py`：交付消融 + 17 类污染注入 + 7 项边界；`--emit-into` 写 `gain_evidence` |
| 文档 | SKILL 187 行、无 SUBMISSION.md、无模板/清单/示例说明、示例结果与 README 描述不一致（README 称合并 1 但示例合并 0） | SKILL 130 行；补 `SUBMISSION.md`、`resources/result-template.json`、`resources/checklist.md`、`examples/README.md`、`examples/example-rules.json`；**示例重做**（6 行覆盖 7 类情形，合并/冲突/区间/缺失全部真实发生且可复跑）；README 重写含实测数字 |
| 其它 | profile 把 "25C pH7" 之类误报为单位 | `do_profile` 仅统计可解析数值的单位 |

## 6. 生态十项（文档 / 复用 / 推广）

| 项 | 说明 |
|----|------|
| 依赖 | Python ≥3.8 标准库（argparse/csv/json/os/re/subprocess/tempfile…），零第三方包、零网络 |
| 安装 | 无需安装；把整个 `submission/` 放到 `/skills/weekly-skill/`，脚本在 `scripts/`，资源在 `resources/` |
| 输入输出 | 输入 `/input/case.json`+`task.md`+可选规则文件；输出 `/app/output/result.json` + 三份辅助产物 |
| 目标用户 | 文献数据整合/系统综述/Meta 分析的数据清洗者，以及被平台调用的 Agent |
| 验收 | `resources/checklist.md` A 段 C1–C14（check 自动判定）+ C 段 5 条最小运行命令（逐条 exit 0） |
| FAQ | 见第 7 节 |
| 限制 | 科学冲突不裁决、跨维度不猜、近似换算须显式声明；见 SKILL 第 6 节 |
| 失败处理 | 坏 JSON→input_error、空表→insufficient_evidence、中断→partial，都落 result.json 且退出 0 |
| 复用 | 换数据只改 `rules.json`（condition/字段字典/同义组/换算规则）；单位表与 trace 说明可直接迁移到其他清洗场景 |
| 版本 | r4（第5期 v2 包，`engine=clean2table-r4/1.0`，`verification.validator` 同值）；历史 r2(69)→r3(72.0) 记录见 `worklog.md` |

## 7. FAQ

- **Q：check 退出码 0 怎么知道过没过？** A：看输出 `[check] PASS` 或报告 JSON 的 `verdict`（pass/fail）；写回时在 `result.json.verification.verdict`。想要旧的非零退出加 `--strict-exit`。
- **Q：verdict=fail 怎么修？** A：优先改 `rules.json` 重跑 `run`；模型层文字（claims/uncertainties）缺项按 problems 逐条补；不要手改 cleaned_table/changelog 的产物字段来"凑过"检查——C7/C14 会复算与比对台账。
- **Q：为什么 `--ablate all` 也显示 PASS？** A：消融臂关闭的是 C7/C10/C11/C13/C14，只剩 C1–C6/C8/C9/C12；干净结果本来就该通过。它的用途是配合污染注入看"漏检"（10/17 vs 17/17）与 `checks_applied` 差额（9 vs 14）。
- **Q：C11 的 dirty_values == unknown_units 太严？** A：这是 r3 的设计约定：每个 unknown_units 计数对应一次脏值登记；若想区分计数语义，请把非脏值的 unknown 归入 pending 而非 unknown_units（引擎已按此实现）。
- **Q：示例能直接当正式结果交吗？** A：不能。示例是合成夹具，只说明接口与行为；平台用 3 个固定案例运行本 Skill 产生正式结果。

## 8. 版本维护

- 改规则：只动 `rules.json`；改引擎语义：同步更新 SKILL 第 3 节校验表、`resources/checklist.md`、`resources/units-table.md` 与 `worklog.md`。
- 版本号：`clean_run.py` 的 `VERSION`、`examples/example-result.json` 的 `result.engine` 与 `verification.validator` 三处一致。
- 发布前：跑 `resources/checklist.md` C 段 5 条命令 + `gain_probe.py --selftest`，全部 exit 0 且 verdict=pass 再归档。

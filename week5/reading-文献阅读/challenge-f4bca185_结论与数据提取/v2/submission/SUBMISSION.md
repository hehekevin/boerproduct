# SUBMISSION — 结论与数据提取 / 文献数据清洗与标准化（clean2table-r4 / 第5期 v2 包）

## 好任务：解决什么真实问题，为什么值得做

文献抽取数据在进入统计前一定经过「清洗」：同一指标有十几种列名写法、单位有 μg/g 与 mg/g 混排、区间值
（3.1-4.4 mg/L）取中点就错、同义物质（Pb(II)/lead ion/Pb2+）不归一就会漏合并、同一实验被重复录入、
不同条件（25C pH7 vs 25C pH8）被错并成一条、未知单位（"12 xyz"）被悄悄删掉或猜一个数。
更麻烦的是**事后追不回**：评审拿到一张干净表，看不出哪个格子被改过、按哪条规则改的、原值是多少、换算怎么复算。

本题要求把一批真实抽取记录端到端清洗成可统计数据表，同时交出变更记录与待确认清单，关键结论可回到原文证据。
四问就是验收线：**规得齐**（字段名/类型/允许值）、**换得准**（原值+公式+精度+trace 可复算）、
**合得对**（判定键含条件指纹，冲突不合并）、**追得回**（改值沿 row_id+rule_id 回原值，不敢确认的单独列出）。

## 好作品：方案或 Skill 怎么用，关键流程、输入输出与适用条件

**Skill**：`clean2table-r4`。`SKILL.md`（130 行）+ 2 个纯标准库脚本 + 规则/单位/模板/清单 4 份资源 + 4 个示意夹具。
设计取向：**语义判断（定规则、看 profile、填 claims）交给模型；确定性判断（计数、复算、台账比对、指针回溯）全部下沉为脚本，且失败也交付。**

**流程（S0–S4，脚本 0 模型请求，退出码恒 0，结论看 `verdict`/`status`）**
1. `clean_run.py skeleton`（第0步必做）：读 `/input/case.json` 的 `output_contract` 落 `result.json` 骨架（status=partial，契约键一个不缺）；
   坏输入/空表也落含契约键的骨架，`status=input_error` / `insufficient_evidence`，退出 0。
2. `clean_run.py profile`：看真实列名、单位令牌、缺失、疑似重复，据此实例化 `/app/work/rules.json`（六类编号规则 FM/UC/SN/MM/AF/DD，每条带 condition/action/rationale/on_fail/priority）。
3. `clean_run.py run`：应用规则产出 `result` 全量产物（cleaned_table 含 `__raw__` 原值影子与行级 `__changes__`/`ledger`；changelog 全量台账；
   convert 带 formula/precision/trace；pending_review；dedup_report；missing_report；anomalies；conflicts；summary；rules_applied；field_mapping），
   同时写 `result.json`、`cleaned.csv`、`changelog.jsonl`、`pending_review.json`。
4. `clean_run.py check --emit-into`：**C1–C14 机械校验**逐项输出 `{id,item,expected,applied,match,note}`，把 `verification`
   （verdict/gates/checks/problems/counts）写回 result.json——评分器不开附件即可核对。
5. `gain_probe.py --result ... --emit-into`（预算 ≥40%）：同输入机制消融 + 污染注入 + 边界自检，把 `gain_evidence` 写回 result.json。

**输入**：`/input/case.json`（output_contract + 抽取记录行）、`task.md`、/input 下可选单位/数字规则文件。
**输出**：`/app/output/result.json`（契约五键 + result + verification + gain_evidence）+ 三份辅助产物。
**适用条件**：Python ≥3.8 标准库、零依赖、无网络；换一批表/换列名只改 `rules.json` 即可重跑，重复运行结果一致。
**边界**：科学冲突只登记不裁决；跨维度换算不猜；近似换算（ppm↔mg/L）须规则显式给系数并标注"近似"；示例全标「示意，非正式答案」。

## 好效果：有无对比与可核验证据

**1) v1 → v2 的真实缺陷与修正（对应 v1 attempt 141377，72.0）**
- v1 `clean_run.py` 在 `do_check` 内容 FAIL、`do_run` 失败分支都 `return 1`，`main` 异常 `return 2`，argparse 错误 exit 2 —— 违反"退出码恒 0、失败也交付"铁律；
  v2 `main` 捕获 `SystemExit`、`parse_known_args` 容错，**任何路径退出 0**（仅 `check --strict-exit` 可选恢复旧语义）。
- v1 校验是散点 print，无逐项记录、无机器可读报告：v2 扩为 **C1–C14**，每项 `{id,item,expected,applied,match,note}`，
  `--out` 出报告 JSON，`--emit-into` 写 `result.json.verification`，五道闸门（contract_complete / trace_recompute / ledger_consistency / dirty_registration / claims_backtrace）四态可读。
- v1 只查 trace 字段"存在"：v2 **C7 真复算**——标量 `round(value_in*net_factor(或 rule_factor)+offset, precision)==value_final==new`，区间 `ends` 双端各自复算；改坏中间值即 FAIL。
- v1 只查 ledger.change_id 在 `__changes__`：v2 **C14** 比对 ledger 的 kind/original/new/rule_id 与对应 changelog 条目逐字段相等、挂对字段、非 merge 变更必须有 ledger。
- v1 只查 pending 非空⇒human_review 非空：v2 **C10** 要求每个 pending_id 在 human_review 中可定位；**C11** 要求 dirty_values 条数==summary.dirty_values==unknown_units 且四类脏值 pending 同号登记。
- v1 只查 claims 字段与 kind：v2 **C13** 要求 source_id 指向已有 row/rule/change、location 指针（changelog:/rows:/uncertainties.dirty_values[]）可解析、evidence 非空。
- v1 失败分支不保证契约键：v2 失败 doc 补 `cleaned_table/changelog/pending_review/summary` 与 DEFAULT_CONTRACT 键。
- v1 无增益层：v2 新增 `gain_probe.py`（交付消融 + 17 类污染注入 + 7 项边界）。
- v1 缺 `SUBMISSION.md`、模板、清单、示例说明；示例结果与 README 描述不一致（README 称合并 1、示例合并 0）：v2 全部补齐并重做示意夹具（6 行真实触发合并/冲突/区间/缺失/脏值）。

**2) 本地实跑数字（在 `submission/` 内执行，均为示意夹具，非正式案例成绩）**
| 步骤 | 实测 |
|---|---|
| `clean_run.py skeleton/profile/run` on `examples/example-case.json` + `example-rules.json` | `rows=6 cols=6 shape=wide`；`status=answered rows_in=6 rows_out=5 changed=15 merged=1 pending=2 dirty=1`；退出码均 0 |
| `clean_run.py check --result examples/example-result.json --case examples/example-case.json` | `PASS verdict=pass`：checks 14/14 applied、failed 0；5 闸门全 enforced；退出 0 |
| `clean_run.py check ... --ablate all` | `checks_applied 9/14`（C7/C10/C11/C13/C14 关闭），`trace_recompute/dirty_registration/claims_backtrace=skipped_ablation`、`ledger_consistency=partial`；退出 0 |
| `gain_probe.py --selftest` | `verdict=pass`：**污染 17 类 full 17/17 vs 消融臂 10/17**（漏检 7 类 = C7×2、C10×1、C11×1、C13×2、C14×1）；**边界 7/7**；退出 0 |
| `gain_probe.py --result ... --emit-into` | 交付消融 `checks_applied 14 vs 9`（Δ5）、`gates_enforced 5 vs 1`（Δ4）；写回 `gain_evidence` |
| 退出码专项 | 坏结果默认 exit=0（verdict=fail）、`--strict-exit` exit=1；缺参数/未知子命令 exit=0；空表 case → `insufficient_evidence` exit=0；坏 JSON → `input_error` exit=0 |

**3) 污染注入 17 类（每类只改一处，对应一条检查；full 17/17，消融 10/17）**
丢 case_id / 丢 uncertainties / case_id 不一致 / status 非枚举 / summary.changed_cells 不符 / changelog.kind 非法 / convert 缺 formula /
trace.value_final 被改（0.26）/ 区间 ends[0].value_out 被改 / 行 `__changes__` 被清空 / human_review 被清空 / dirty_values 被清空 /
claim.kind 非法 / claim 缺 evidence / claim.source_id 指向不存在的 UC99 / claim.location 指向不存在的 changelog:C9999 / ledger.original 被改（999 ug/g）。
消融臂漏掉的 7 类正是被关闭的 C7/C10/C11/C13/C14。

**4) 边界 7/7**
干净基线 PASS；两次运行 problems 与各 check 判定完全一致（确定性）；空对象输入诚实 FAIL 不崩溃；非对象输入降级 FAIL 不崩溃；
result 文件不存在时 `do_check` 返回 0 且 verdict=fail；子进程端到端空表 case → exit 0 且 `status=insufficient_evidence`；
坏 JSON case → exit 0 且 `status=input_error` 且写得出 result.json。

**5) 诚实边界**
- 上述是**机制消融**（关 C7/C10/C11/C13/C14）与**污染自测**，**不等于**平台「基础 Agent vs 参赛 Skill」的白板对照；平台对照由组织方生成与评分，本包不冒充、不预置正式案例答案。
- 消融只关校验闸门，不改变清洗引擎的换算/归一/去重语义；污染注入在合成示意基线上进行，覆盖校验层缺陷类别，不代表真实 3 个固定案例的全部失败模式。

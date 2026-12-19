# SUBMISSION — Running and Validating Numerical Methods / 论文复现（repro-verify / 第5期 v2 包）

## 好任务：解决什么真实问题，为什么值得做

"论文复现"最常见的问题不是算不出来，而是**说不清哪一步对不上**：论文给的参数找不到出处（正文一个值、代码默认值另一个值）、
容差在结果出来之后才"按需"放大、计算值其实没有真跑、超容差只写一句"环境不同"没有定位、结论口径比证据说得更满。
下游读者拿到一份复现报告，没法判断哪些数字可复算、哪些材料本来就缺、每一条不一致到底归因到哪。

本题给定论文材料与包内候选数值方法，要求交出可被 Agent 调用的 Skill：参数按三类来源复原并登记冲突、
候选方法**实际运行**、指标用**事前声明容差**机械对照、差异**逐条归因**、给出四级复现结论、每个可复算数字可回证。
它是科研可信度审查、方法复现、评测基线复核的通用底座。

## 好作品：方案或 Skill 怎么用，关键流程、输入输出与适用条件

**Skill**：`repro-verify`（v2）。`SKILL.md`（142 行）+ 4 个纯标准库脚本 + 1 组合成示意材料 + 模板/清单。
设计取向：**语义判断交给模型（参数归类、归因、措辞），确定性判断全部下沉为机械校验（容差复算、覆盖计数、引文逐字回证），且失败也交付。**

**流程（S0–S4，脚本 0 模型请求，退出码恒 0，结论看 `verdict`）**
1. `build_skeleton.py`（S0，必做第一个动作）：读 `case.json` 的 `output_contract` 落 `result.json` 骨架（`status=partial`），
   扫描 `/input` 建材料清单并预填 `candidates[]`（`ran=false`），生成 `/app/work/declared_tolerances.json` 容差声明模板；
   输入不可读时落 `status=input_error` 骨架，退出 0。
2. 模型 S1 参数复原：`parameters[]` 每行 `source_class ∈ paper_explicit | code_inferred | self_set`，冲突记双方位置（**论文明确值优先**），
   `recomputable=false` 必写 `missing_for_recompute`，环境快照照实写；**事前容差写进声明文件，验算前完成**。
3. 模型 S2 实跑候选：每个候选读入口 → 用复原参数实际执行 → `run_log` 记关键输出；跑不了写 `ran=false + failure_stage(parse|import|run|output)`。
4. 模型 S3 指标对照与归因：`metric_checks[]` 的 `paper_value` 逐字摘自论文、`computed_value` 取自实跑、
   `within_tolerance` 按 `|paper−computed| ≤ tol` 机械复算；超容差项写 `attributions[]`（`environment|data|implementation|paper_underspecification` + `evidence` 指到具体位置）。
5. 模型 S4 claims + 机械自检：每个可复算数字一条 claim（含逐字 `quote`）；`verify_check.py` 跑 **C1–C12** 并把
   `verification`（四态 `gates` + `checks` 三元组 `{id,item,expected,applied,match,note}` + `problems`）写回 result.json；
   `schema_guard.py` 核契约；`gain_probe.py`（剩余预算 ≥40% 时）把机制消融与污染自测写回 `gain_evidence`。

**输入**：`/input/case.json`（`output_contract` + 候选方法清单）、`/input` 材料文本、`task.md`。
**输出**：`/app/output/result.json`（`case_id/status/result/claims/uncertainties/changelog/verification/gain_evidence`），
工作区 `declared_tolerances.json`、`verify_check.json`、`gain_probe.json`。
**适用条件**：有论文声明 + 可运行候选方法的复现/验算任务；Python ≥3.8 标准库、零依赖、无网络；示例全部标「示意，非正式答案」。
**边界**：只验算包内候选方法，不拉外部仓库/不装 pip 依赖；合成试验 ≠ 原作者复现；材料不可得时引文闸门降为 `skipped_not_provided` 且不得宣称已核对。

## 好效果：有无对比与可核验证据

**1) v1 → v2 的真实缺陷与修正（对应 12-04 提交 attempt 141376，72.0）**
- v1 的 `verify_check.py` / `schema_guard.py` 在内容级 FAIL 或参数错误时 `return 1` —— 违反"退出码恒 0、失败也交付"铁律；
  v2 两脚本**任何路径退出 0**（`--strict-exit` 可选恢复旧语义），结论只看 `verdict`。
- v1 只有 6 类检查、无逐项记录：v2 扩为 **C1–C12** 并逐项输出 `{id,item,expected,applied,match,note}`，四道可消融闸门
  （`tolerance_recompute / tolerance_declared / claims_coverage / quote_verbatim`）以四态写入 `result.json.verification`，评分器免开附件即可核对。
- v1 只查 `within_tolerance=true` 但超容差（单向）：v2 **双向复算**——`false` 却在容差内也 FAIL；容差字符串带后缀（如 `±10%（事前声明）`）可解析（取开头 ±数值%）。
- v1 不比对事前声明：v2 **C8** 读 `/app/work/declared_tolerances.json` 并与 `metric_checks[].tolerance` 比对，事后调大容差直接 FAIL。
- v1 无引文回证：v2 **C11** 把 `claims[].evidence[].quote` 空白归一化后在材料文本中做子串回证（抓改写/编造），并**自动排除被校验 result 自身**出证据池（避免自己回证自己）。
- v1 示例只有 3 条 claims 且无逐字材料可回证：v2 补合成论文摘录 `examples/paper-excerpt.md` 与 `examples/declared_tolerances.json`，claims 扩为 6 条覆盖 6 处可复算数字。
- v1 无增益层：v2 新增 `gain_probe.py`（同输入机制消融 + 21 类污染注入 + 5 项边界）。

**2) 本地实跑数字（在本包 `submission/` 内直接执行，均为示意夹具，非正式案例成绩）**
| 步骤 | 实测 |
|---|---|
| `build_skeleton.py --case examples/example-case.json --input-root examples` | `case_id=demo-repro-001 | contract 字段 6 个 | 文件 4 个`，退出码 0 |
| `verify_check.py --result examples/example-result.json --case examples/example-case.json --input-root examples --tolerances examples/declared_tolerances.json` | `PASS`：checks_total 12 / applied 12 / failed 0；quotes_checked 6；material_files 3；四道闸门全 `enforced`；退出码 0 |
| `schema_guard.py --result examples/example-result.json --case examples/example-case.json` | `PASS: 结构完整（case_id=demo-repro-001）`，退出码 0 |
| `gain_probe.py --selftest` | `verdict=pass`：**污染 21 类 full 臂 21/21 vs 消融臂 15/21**；边界 5/5；基线 full 臂 PASS |
| `verify_check.py ... --emit-into` + `gain_probe.py --result ... --emit-into` | result.json 新增 `verification` 与 `gain_evidence`；交付模式消融 `checks_applied 12 vs 8`（Δ4）、`problems 0 vs 0`、`gates_enforced 4 vs 0` |

**3) 污染注入 21 类（每类只改一处，对应一条检查；full 臂 21/21 命中，消融臂 15/21）**
丢 case_id / 丢契约字段 / status 非枚举 / 参数 source_class 非枚举 / self_set 无理由 / 参数 recomputable 缺 missing /
候选 ran=false 无 failure_stage / 未运行候选却给 computed_value / 指标只给 paper_value / 缺容差 / 指标 recomputable 缺 missing /
`within_tolerance=true` 但超容差 / `within_tolerance=false` 但在容差内 / 容差被事后改成 ±50% / 归因枚举非法 /
`not_reproduced` 无归因 / `reproduced` 却有超容差行 / claims 为空 / claim 缺 evidence / 编造引文 / 缺 python_version。
消融臂漏掉的 6 类正是被关闭的 C7/C8/C10/C11（2+1+2+1）。

**4) 边界 5/5**
干净基线 PASS；两次运行 problems 与各 check match 完全一致（确定性）；空对象输入诚实 FAIL 不崩溃；非对象输入降级 FAIL 不崩溃；
材料目录不存在时 `quote_verbatim` 闸门自动变 `skipped_not_provided`（不虚报已核对）。

**5) 诚实边界**
- 上述是**机制消融**（关 C7/C8/C10/C11）与**污染自测**，**不等于**平台「基础 Agent vs 参赛 Skill」的白板对照；
  平台对照由组织方生成与评分，本包不冒充、不预置正式案例答案。
- 污染注入在合成基线上进行，覆盖的是校验层缺陷类别，不代表真实论文案例的全部失败模式。

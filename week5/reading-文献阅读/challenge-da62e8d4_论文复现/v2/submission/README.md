# repro-verify — 论文复现与方法验证 Skill（第5期 v2 包）

对包内候选数值方法"实际运行 + 参数三类复原 + 事前容差机械复算 + 差异逐条归因 + claims 逐字回证"，
产出 `result.json`（含 `verification` 与 `gain_evidence`）。纯 Python 3 标准库，零第三方依赖，**脚本任何路径退出码恒 0**（结论看 `verdict` 字段）。

## 1. 文件清单

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 技能本体（8 条强制协议 + S0–S4 流程 + schema + C1–C12 检查表 + 异常处置 + 限制），142 行 |
| `scripts/build_skeleton.py` | S0：读 case.json 的 output_contract 落骨架 result.json、扫 /input 建材料清单、生成 `declared_tolerances.json` 模板 |
| `scripts/verify_check.py` | C1–C12 机械校验（12 项，输出 `checks` 三元组 + 四态 `gates`）；`--ablate all` 消融；`--emit-into` 回写 result.json.verification；恒 0 退出 |
| `scripts/schema_guard.py` | 输出契约守卫（output_contract 全字段 + case_id）；恒 0 退出 |
| `scripts/gain_probe.py` | 增益探针：同输入机制消融（full vs `--ablate all`）+ 21 类污染注入自测 + 5 项边界；`--emit-into` 回写 gain_evidence |
| `resources/result-template.json` | result.json 结构模板（占位符，示意，非正式答案） |
| `resources/checklist.md` | 交付前 12 条自查清单 |
| `examples/` | 合成案例（demo-repro-001）：example-case.json / example-result.json / paper-excerpt.md / declared_tolerances.json，**全部为示意材料，非正式答案** |
| `examples/README.md` | 示例使用说明与「示意」声明 |
| `SUBMISSION.md` | 提交说明三块：好任务 / 好作品 / 好效果 |
| `worklog.md` | 本轮（v2）改动与实跑记录 |

## 2. 快速开始（评测环境路径）

```bash
# S0 先落骨架（必做第一个动作）
python3 /skills/weekly-skill/scripts/build_skeleton.py --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work
# ……模型按 SKILL.md S1–S3 完成参数/运行/指标对照/归因/claims，并填 /app/work/declared_tolerances.json
# S4 自检（退出码恒 0，看 verdict 字段）
python3 /skills/weekly-skill/scripts/verify_check.py --result /app/output/result.json --case /input/case.json \
  --input-root /input --tolerances /app/work/declared_tolerances.json --out /app/work/verify_check.json --emit-into
python3 /skills/weekly-skill/scripts/schema_guard.py --result /app/output/result.json --case /input/case.json
python3 /skills/weekly-skill/scripts/gain_probe.py --result /app/output/result.json --input-root /input \
  --tolerances /app/work/declared_tolerances.json --out /app/work/gain_probe.json --emit-into   # 剩余预算≥40%时
```

脚本定位（校验式 `find`，空结果不静默降级）：
`SK=$(dirname "$(find /skills /app -maxdepth 6 -type f -name verify_check.py 2>/dev/null | head -1)")；[ -f "$SK/verify_check.py" ] || SK=/skills/weekly-skill/scripts`

## 3. 输入与输出

- 输入：`/input/case.json`（含 `output_contract`、候选方法清单）、`/input` 材料文本（论文摘录/候选方法）、`/input/task.md`。
- 输出：`/app/output/result.json`
  - 顶层：`case_id / status / status_reason(可选) / result / claims / uncertainties / changelog / verification / gain_evidence`
  - `result`：`material_gaps / environment / parameters[] / candidates[] / metric_checks[] / attributions[] / verdict / verdict_basis`
  - `verification`：`verdict`、`gates`（`tolerance_recompute / tolerance_declared / claims_coverage / quote_verbatim` 四态）、`checks[]`（`{id,item,expected,applied,match,note}`）、`problems[]`
  - `gain_evidence`：`delivery_ablation{arms,delta}`、`pollution_ablation{defects_total,caught_by_full_arm,caught_by_degraded_arm,...}`、`boundaries[]`、`mechanism_metric_map[]`、`failure_conditions[]`、`honest_note`
- 工作区产物：`/app/work/declared_tolerances.json`、`verify_check.json`、`gain_probe.json`。

## 4. 本机实测（v2 自检表，全部在 `submission/` 内实跑）

| 步骤 | 命令 | 实测输出 |
|---|---|---|
| 骨架 | `build_skeleton.py --case examples/example-case.json --input-root examples` | `case_id=demo-repro-001 | contract 字段 6 个 | 文件 4 个 | 候选方法 0 个`，退出码 0 |
| 校验 | `verify_check.py --result examples/example-result.json --case examples/example-case.json --input-root examples --tolerances examples/declared_tolerances.json` | `PASS`：checks_total 12 / applied 12 / failed 0；quotes_checked 6；material_files 3；四道闸门全 `enforced`；退出码 0 |
| 契约 | `schema_guard.py --result examples/example-result.json --case examples/example-case.json` | `PASS: 结构完整（case_id=demo-repro-001）`，退出码 0 |
| 增益 | `gain_probe.py --selftest` | `verdict=pass`：污染 21 类 **full 21/21 vs 消融臂 15/21**；边界 5/5；基线 PASS；退出码 0 |
| 回写 | `verify_check.py ... --emit-into` + `gain_probe.py --result ... --emit-into` | result.json 新增 `verification` 与 `gain_evidence`；交付模式消融 `checks_applied 12 vs 8`（Δ4），`gates_enforced 4 vs 0` |

## 5. v1 → v2 改动（相对 12-04 提交的 v1，attempt 141376 得 72.0）

| 项 | v1 | v2 |
|---|---|---|
| 退出码 | verify_check / schema_guard 内容失败或参数错返回 1 | **恒 0**（`--strict-exit` 可选保留旧语义）；结论看 `verdict` |
| 检查粒度 | 6 类（枚举/容差/归因/claims/环境） | **C1–C12**，逐项输出 `{id,item,expected,applied,match,note}` 三元组 + 四态 gates，写回 result.json.verification |
| 容差一致性 | 只查 `within_tolerance=true` 但超容差 | 双向复算（true/false 任一方向矛盾都 FAIL）+ C8 比对事前声明文件（禁事后调容差）+ 容差后缀容忍（`±10%（事前声明）`） |
| 引文 | 无 | **C11 逐字回证**：claims[].evidence[].quote 须在材料中逐字存在（空白归一化子串），排除被校验 result 自身，避免自己回证自己 |
| claims 覆盖 | 只查"有数字但 claims 空" | C10 计数覆盖（参数数值 + metric_checks 双值 + 归因 delta），且逐条查 kind/source_id/location/evidence |
| 增益层 | 无 | `gain_probe.py`：同输入机制消融 + 21 类污染 + 5 项边界，`--emit-into` 写入 gain_evidence |
| 文档 | SKILL 181 行，无 SUBMISSION.md / 模板 / checklist | SKILL 142 行；补 `SUBMISSION.md`、`resources/result-template.json`、`resources/checklist.md`、`examples/README.md`、`examples/paper-excerpt.md`、`examples/declared_tolerances.json` |
| 示例一致性 | example-result 仅 3 条 claims，且无逐字材料可回证 | 补合成论文摘录 `paper-excerpt.md` + 容差声明文件，claims 扩为 6 条覆盖全部可复算数字，C11 6/6 命中 |

## 6. 生态十项

1. **依赖与版本**：Python ≥3.8 标准库；零第三方依赖；无网络。
2. **安装**：无需安装，把 `submission/` 挂到技能路径即可；脚本用校验式 `find` 定位。
3. **输入**：`/input/case.json` + `/input` 文本材料 + `task.md`。
4. **输出**：`/app/output/result.json`（含 `verification` / `gain_evidence`）。
5. **目标用户与场景**：需要核对"论文里的参数/指标能不能跑出来"的科研阅读、复现审查、方法评测场景。
6. **验收标准**：`verify_check` 的 `verdict=pass`、`schema_guard` PASS、`gain_probe` verdict=pass、checklist 12 条全过。
7. **最小自检清单**：见「4. 本机实测」5 条命令，逐条可复制运行，均应退出码 0。
8. **FAQ**：见下节。
9. **限制**：仅包内候选方法、stdlib-only、合成试验≠原作者复现、C11 只做逐字子串（不匹配改写）。
10. **版本与维护**：v2（2026-12-19）；改脚本后必重跑第 4 节 5 条命令 + 确认 `gain_probe` 仍为 21/21 与 5/5。

## 7. FAQ

**Q：为什么校验失败也返回 0？** 平台强调「失败也交付」，非 0 退出码会打断 Agent 主流程；结论写在报告的 `verdict` 与 `problems`（每条带 `C#:` 编号）里。
**Q：`within_tolerance` 为什么不能手填？** C7 会按 `|paper−computed| ≤ tol` 双向复算，手填反了直接 FAIL。
**Q：容差被改了会怎样？** C8 把 `metric_checks[].tolerance` 与 `/app/work/declared_tolerances.json` 比对，不一致 FAIL（禁止事后调容差）。
**Q：引文被判假？** C11 要求 `quote` 在 `/input` 文本材料中逐字存在（空白归一化）；改写/翻译后的句子不算。
**Q：材料拿不到（只有 PDF 二进制）？** C11 闸门为 `skipped_not_provided`，此时不得宣称"引文已核对"；请先把 PDF 文本导出成 `.txt` 放进 `/app/work` 或改用可读摘录。

## 8. 版本与维护

- v2（2026-12-19，第5期第 2 版）：C1–C12 重写、恒 0 退出、`--ablate`/`--emit-into`、gain_probe（21 污染 + 5 边界）、示例对齐（paper-excerpt + 容差声明 + 6 claims）、README/SUBMISSION/模板/checklist 补齐；SKILL 142 行。
- v1（2026-12-04，第5期第 1 版）：3 脚本原型，得 72.0。

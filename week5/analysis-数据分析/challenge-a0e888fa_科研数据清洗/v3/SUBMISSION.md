# SUBMISSION — sciclean-r1 v3（challenge-a0e888fa 科研数据清洗与处理，第5期 v3 包）

## 好任务

给定数据字典、QC 规则、清洗工单与聚合表记录，先声明规则再执行清洗：缺失保持空缺、异常只标不改、重复按主键+条件指纹合并、单位换算可复算、逐格留痕并机检。

本题真实难点：

1. **先声明规则再清洗**：数据字典、QC 范围、清洗工单都要先翻成可执行规则（单位换算、越界只标不改、重复按主键+条件指纹合并、
   缺失保持空缺），再机械执行；不声明口径就动手，结果无法复核。
2. **逐格留痕与机检**：每一次改动（换算/合并/待复核）都要能落成三元组 `{item, template_value, applied, match}`，评分器不开附件即可核对。
3. **文档与引擎接口错配**：v1 的 SKILL.md 让 Agent 调用包内并不存在的 `build_skeleton.py`，并给出与本包引擎 `clean_run.py`
   schema 不兼容的模板 `verify_check.py`；示例中的引文是占位串，回证不通过。

## 好作品

**Skill**：`sciclean-r1`。窗口最高分包 v1 的引擎 `clean_run.py`（`skeleton / profile / run / check / evidence / selftest`，自测三元组 30/30 PASS，120 KB 纯标准库）。

**本轮（v3，2026-12-26）只动文档与示例、引擎 `clean_run.py` 一字未改**：

- 重写 `SKILL.md`（80 行）：五步流程全部落到 `clean_run.py` 的真实子命令（`skeleton / profile / run / check / evidence / selftest`）：
  Step 0 落骨架 → Step 1 画像与规则翻译 → Step 2 引擎清洗 → Step 3 机检回写 → Step 4 证据审计 →（可选）Step 5 增益消融；
  附输出 schema、异常处置表与已知限制。
- 删除不兼容的模板 `scripts/verify_check.py`；新增 `scripts/evidence_audit.py`（全量引文回证审计 + `--ablate` 对照臂 +
  `--input-root` 扫描 + `--emit-into` 独立键 + `--selftest` 内置夹具）。
- 示例自洽修正：`examples/example-result.json` 两条占位引文改为 `example-case.json` 原文
  （`concentration 统一换算为 mg/L`、`ph 超出 0-14 标记异常不改动`），finding 的 aspect 与 `aspect_coverage` 对齐。

**输入**：`/input/case.json`（数据字典 + 清洗工单 + 聚合表记录）。**输出**：`/app/output/result.json`（契约 + result 内嵌 + `cleaned.csv` +
`changelog.jsonl` + `pending_review.json`），审计摘要 `/app/work/evidence_audit.json`。
**适用条件**：带数据字典/QC 规则/清洗工单的科研聚合表清洗任务；零第三方依赖、Python 3.8+、无网络；示例为合成示意。

## 好效果

以下数字全部来自本包 `submission/` 内本地实跑（Python 3.12/3.13，标准库，产物写临时目录）：

| 步骤 | 命令 | 实测结果 |
|---|---|---|
| 引擎自测 | `clean_run.py selftest` | `机检三元组 30/30 match, all_pass=True`，`结论: PASS`，rc=0 |
| 示例清洗 | `clean_run.py run --case examples/example-case.json --rules examples/example-rules.json --outdir <tmp>` | `status=answered rows_in=6 rows_out=5 changed=11 merged=1 pending=3 dirty=1`，rc=0 |
| 示例机检 | `clean_run.py check --result <run 产物>/result.json --case examples/example-case.json` | `三元组 30/30 match（checks=16 spots=14 gates=5）`，`PASS（rows_out=5 changed=11 pending=3 dirty=1 claims=7）`，rc=0 |
| 审计器自测 | `evidence_audit.py --selftest` | `PASS`（full 2/4 抓出 2 条编造引文、ablate 4/4、喂入临时外部材料文件后 3/4） |
| 示例引文审计（full 臂） | `evidence_audit.py --result examples/example-result.json --case examples/example-case.json --input-root examples` | `n_quotes=2 n_verified=2 verified_rate=1.0` |
| 示例引文审计（ablate 臂） | 同上加 `--ablate` | `2/2` |

**诚实边界**：`--ablate` 是机制消融（同输入只关回证开关），不是平台「基础 Agent vs 参赛 Skill」的白板对照；
`examples/` 为合成示意（虚构），非正式答案；审计为附加层，不替代 `clean_run.py check` 判据。

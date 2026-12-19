# SUBMISSION — Research Reading 02: Interpreting Scientific Figures（chart2data / v7，第5期 v2 包）

## 好任务：解决什么真实问题，为什么值得做

科研图表是论文里信息密度最高、也最容易被"看图说话"的部分：一张图上多条曲线、双轴、误差棒、显著性标记、图例文字，
读出来的数字要同时满足三件事才可信——**位置对得上**（哪个像素点、哪条系列、哪根轴）、**数值可回证**（能回到图上/表里的字面依据）、
**误差说清楚**（目测精度、不可读项如实登记）。基础 Agent 在这个任务上的典型失效是：
把示意图当数据图编数值、图例写不逐字、系列数和曲线数对不上、单位量级混（mV 当 V）、读数没有定位与误差、
未给像素的图注列被"补"出数据。这些都是下游做元分析/复现时最致命的错误。

本题固定 3 个科研案例，要求围绕"科研图表解析"交出可被 Agent 调用的 Skill，并在真实材料上产出可复核的结构化结果。
值得做的原因很直接：图表→结构数据的抽取是证据综合、数据库建设、可复现审查的第一道关。

## 好作品：方案或 Skill 怎么用，关键流程、输入输出与适用条件

**Skill**：`chart2data`（v7）。`SKILL.md`（133 行）+ 5 个纯标准库脚本 + 1 组合成示意样例 + 结构模板。
设计取向：**先落骨架保证失败也交付，再按工单逐对象解析，最后用机械闸门把"编数据"堵死**。

**流程（四阶段，全部命令 `python3`，所有脚本任何路径退出码恒 0，判据在报告的 `verdict` 字段）**
1. `build_workorder.py`（Stage 0，必做第一个动作）：读 `/input/case.json` 的 `organizer_supplied_scope` 生成工单
   `images[]`/`tables[]`，并写 `/app/output/result.json` 骨架（`case_id`+五字段通用契约+每对象 `status=unprocessed`）；
   输入不可读时落 `status=input_error` 骨架并退出 0。
2. 对象分类（Stage 1）：按图内容本身分类——`photo`/`schematic` 只做定性描述并把定量记 `not_applicable`（不编数）；
   `plot` 进标定读数；表格对象逐字转录。
3. 标定读数 / 表格转录（Stage 2a/2b）：数据图声明轴类型/刻度/单位/轴终点 `end`，两个已知刻度点标定像素→数据映射，
   每条系列至少首/中/尾 3 点，每条读数带 `units`/`approx`/`reading_error`/`how`/`source_locator`；表格逐字保留不换算。
4. 校验交付（Stage 3）：
   - `chart_check.py`：14 条业务闸门（对象全覆盖、状态诚实、plot 必有 axes、照片禁 readings、数值回证、图例-分类数、
     颜色映射、轴范围、图例逐字双向映射、单位量级一致、读数定位、表全量、inventory 一致），把校验三元组
     `{item, template_value, applied, match}` 与闸门四态（`enforced / skipped_not_provided / not_found / unreadable`）
     写回 `result.json.verification`，评分器不开附件即可核对；支持 `--ablate` 消融开关；
     非 approx 且无回证的读数=FAIL 并列入 `unbacked_readings`，approx 无回证的降级 `human_review`。
   - `schema_guard.py`：输出契约字段核对 + `claims[].evidence.quote` ≤40 字且必须在材料中逐字命中（抓编造引文）。
   - `metrics_embed.py`：把增益对照（五项指标两套数字 + 污染对照 + 机制→指标映射 + 边界 + 失效条件）与效率计数
     回写到 `result.json.gain_evidence` / `efficiency`。
   - `gain_probe.py`（可选，仅当剩余预算 ≥40%）：纯标准库 PNG 编解码 → 同一张合成 PNG 上跑 full / degraded 两条读图管线，
     由独立裁判（第三份代码）打分；并内置 8 类污染注入自测。

**输入**：`/input/case.json`（工单 + `output_contract`）、`/input` 材料（`material.json`、`artifacts/*.png`、`task.md`）。
**输出**：`/app/output/result.json`（顶层 `case_id / status / status_reason / result / claims / uncertainties / changelog / verification / gain_evidence / efficiency`），
工作区产物 `workorder.json`、`chart_check.json`、`metrics.json`。
**适用条件**：有图/表材料的科研文献阅读任务；零第三方依赖（Python 3.8+ 标准库）；无网络；示例经 `examples/` 合成夹具标「示意，非正式答案」。

**本次相对上一提交包（v1，12-04 提交）的改动**
- 删除误入提交根目录的 `--workdir/` 目录（内含二进制 `fixture-chart.png`）——提交包必须只含文本，该二进制来自把
  `gain_probe.py --selftest --workdir` 的相对路径写错，v2 起自检一律用临时目录 `/tmp/...`，不落在 `submission/` 内。
- 新增 `SUBMISSION.md`（本文件）与 `resources/result-template.json`（结构模板，占位符、非正式答案）。
- `SKILL.md` / `README.md` 的脚本定位改为校验式 `find`（命中且 `$SK/chart_check.py` 存在才采用，空结果回退显式路径）。
- README 资源清单与版本记录补齐（v7 条目）。

## 好效果：有无对比与可核验证据

以下数字全部来自本版 `submission/` 内**本地实跑**（`python3` 直接执行，产物在临时目录，未改随包示例）。

**1) 自检链（示意夹具，非正式案例成绩）**
| 步骤 | 命令 | 实测结果 |
|---|---|---|
| ① 工单+骨架 | `build_workorder.py --case examples/example-case.json --input-root examples ...` | `images=1 tables=1`，并提示 `artifacts/demo-fig1.png` 为示意占位缺失（按缺口处理），退出码 0 |
| ② 结构守卫 | `schema_guard.py --result examples/example-result.json ...` | `verdict=pass`，`case_id=demo-chart-001` 契约完整，退出码 0 |
| ③ 业务闸门 | `chart_check.py --result examples/example-result.json --workorder ...` | `verdict=pass`；8 个闸门全 `enforced`；3 条近似读数无回证自动降级 `human_review`；退出码 0 |
| ④ 增益回写 | `metrics_embed.py ... --skills-dir .` | `verdict=pass`；checks_applied 14 vs 5（差 9）；效率计数已写入 `result.json`，退出码 0 |
| ⑤ 像素双臂 | `gain_probe.py --selftest --workdir /tmp/...` | `verdict=pass`，见下表 |

**2) 增益对照（机制消融，真跑两臂，非平台白板对照）**

像素级双臂（同一张合成 PNG，独立裁判打分）：

| 指标 | full 臂（标定+图例匹配+单位+定位） | degraded 臂（整图假设+色相命名+不传单位+无定位） |
|---|---|---|
| 读数提取准确率 | 1.0 | 0.1667 |
| 数值回证率 | 0.6667 | 0.0 |
| 图例-系列一致率 | 1.0 | 0.0 |
| 需人工核对条目数 | 2 | 6 |
| 步骤数 | 9 | 7 |

校验闸门消融（同一交付物/工单/材料目录，仅 `--ablate` 开关不同）：`checks_applied` 14（8 闸门 enforced）vs 5（4 闸门 `skipped_not_provided`），差 9。

污染注入自测（在**副本**上注入 8 条已知缺陷，各对应一条闸门：系列多声明、读数越轴、缺 approx、缺定位、非 approx 无回证、缺颜色条目、inventory 不一致、缺 changelog）：
正常臂 **8/8 命中**，退化臂（`--ablate all`）**6/8**（漏掉 `reading_locator` 与 `numeric_backevidence` 两条）。

**3) 诚实边界**
- 上述数字是**机制消融**（关标定/图例匹配/回证/闸门）与**污染自测**，**不等于**平台「基础 Agent vs 参赛 Skill」的白板对照；
  后者由组织方生成与评分，本包不冒充、不预置正式答案。
- 像素级数字来自**合成自检夹具**（真值已知才能算准确率），只证明机制可复现，**不得当作正式案例成绩**。
- 上一提交（attempt 141374，12-04）状态为 `pending_review` 未出分（`countsTowardQuota=false`），本包按"修硬伤+重新自检"重交，
  未引入新脚本、不改变已实测的校验行为。

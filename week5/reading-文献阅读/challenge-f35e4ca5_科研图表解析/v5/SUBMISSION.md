# SUBMISSION — Research Reading 02: Interpreting Scientific Figures（chart2data / v8，第5期 v3 包）；本轮 v5 增量：新增全量引文回证审计（evidence_audit.py，只加不改）

## v5 增量（12-26，以窗口最高分包 v3 62.0 为基线，只加不改）

- 新增 `scripts/evidence_audit.py`（零依赖、退出码恒 0）：扫描 `result.json` 中所有 `quote / excerpt / quote_text`
  （`claims[].evidence[]` 等任意嵌套），去空白规范化后与 `/input` 全部文本材料逐字比对——来源 = `--case` 的 JSON 字符串 +
  `--input-root /input` 扫到的 json/jsonl/md/txt/csv/tsv/yaml/xml/html/log（单文件 ≤2MB、最多 300 个）+ `--extra`；
  输出 `n_quotes / n_verified / n_unverified / verified_rate`、`unverified` 清单（path + 引文头）、`per_aspect` 计数；
  `--ablate` 为盲信引文的对照臂；`--emit-into` 写 `result.json.evidence_audit` 独立键；`--selftest` 内置 4 条夹具 +
  临时外部材料文件自测。
- `SKILL.md` 末尾追加「交付前证据审计（v5 增量，只加不改）」：在 `schema_guard` / `chart_check` / `material_extract --claims`
  之后再跑一遍；不替代原闸门判据；`SKILL.md` 149 行（≤150）。
- 示例：`examples/example-result.json` 两条 claims 引文字面取自 `examples/material.json`（`55.7 ± 2.0`、
  `S1 系列在 x=10 处 y=48.2 MPa`）。实测全链：`build_workorder` images=1 tables=1（示意占位图缺失按缺口处理）；
  `material_extract --claims` quotes 2/2；`chart_check` verdict=pass（8 闸门全 enforced，3 条近似读数降级 human_review）；
  `schema_guard` verdict=pass；`metrics_embed` verdict=pass（checks_applied 差 9）；
  `evidence_audit --input-root examples`：n_quotes=2 n_verified=2 verified_rate=1.0（source_chars=11650），`--ablate` 同为 2/2；
  对照：不给 `--input-root` 时 0/2（两条引文在 material.json 而不在 case.json 中，被抓）→ delta=2；
  `evidence_audit.py --selftest` PASS（full 2/4、ablate 4/4、喂入临时外部材料后 3/4）。
- 工作机制仍为 v3 的七脚本链（build_workorder → img_probe / material_extract → chart_check / schema_guard /
  gain_probe / metrics_embed），本轮未改其判据；`--ablate` 是机制消融，不是平台白板对照；`examples/` 均为合成示意。

## 好任务：解决什么真实问题，为什么值得做

科研图表是论文里信息密度最高、也最容易被"看图说话"的部分：一张图上多条曲线、双轴、误差棒、显著性标记、图例文字，
读出来的数字要同时满足三件事才可信——**位置对得上**（哪个像素点、哪条系列、哪根轴）、**数值可回证**（能回到图上/表里的字面依据）、
**误差说清楚**（目测精度、不可读项如实登记）。基础 Agent 在这个任务上的典型失效是：
把示意图当数据图编数值、图例写不逐字、系列数和曲线数对不上、单位量级混（mV 当 V）、读数没有定位与误差、
未给像素的图注列被"补"出数据、**表格靠手抄串行漏格**、**引文靠记忆写而不回查原文**。这些都是下游做元分析/复现时最致命的错误。

本题固定 3 个科研案例，要求围绕"科研图表解析"交出可被 Agent 调用的 Skill，并在真实材料上产出可复核的结构化结果。
值得做的原因很直接：图表→结构数据的抽取是证据综合、数据库建设、可复现审查的第一道关。

## 好作品：方案或 Skill 怎么用，关键流程、输入输出与适用条件

**Skill**：`chart2data`（v8）。`SKILL.md`（142 行）+ 7 个纯标准库脚本 + 1 组合成示意样例 + 结构模板。
设计取向：**先落骨架保证失败也交付，再按工单逐对象解析，逐字誊写/回证交给确定性脚本，最后用机械闸门把"编数据"堵死**。
本版新增两个确定性工具，把上一版（v2）里最依赖模型眼力的三件事变成可复跑的脚本动作：

- `material_extract.py`：扫描 `/input` 材料，**逐字**抽取工单要求的表格（`tables[]`：columns/rows 原值，空单元记 `"missing"`，不换算不补造），
  建段落索引（`paragraphs[]`），并可按 `--claims` 对 `result.json` 的引文**逐字回证**（命中给 `source_file/paragraph_id/offset`，
  未命中给 `prefix_hint`；表格单元格命中给 `table_id`）；工单声明但材料里没有的表进 `missing_tables`，明确列为缺口。
- `img_probe.py`：纯标准库 PNG 探测（零 PIL/numpy）——字节数/sha256 校验、IHDR 元数据、主色簇、高饱和色团（色相分箱+bbox+质心）、
  暗线轴线候选（行/列扫描 + span）、**刻度像素坐标**（x 轴下方/ y 轴左侧条带暗段中心）、`plot_area_px`、启发式图像分类
  （plot/schematic/photo，标注"启发式提示，仅参考"）、可选 OCR（PATH 上无 tesseract/ocr-tool 时如实记 `available:false`）、
  局部放大裁片（`--crop/--zoom/--crop-out`）。解码子集外的图（隔行/调色板低比特/非 PNG/超像素上限）只返回元数据并写原因，**退出码恒 0**。

**流程（四阶段，全部命令 `python3`，所有脚本任何路径退出码恒 0，判据在报告的 `verdict` 字段）**
0. `build_workorder.py`（Stage 0，必做第一个动作）：读 `/input/case.json` 的 `organizer_supplied_scope` 生成工单
   `images[]`/`tables[]`，并写 `/app/output/result.json` 骨架（`case_id`+五字段通用契约+每对象 `status=unprocessed`）；
   输入不可读时落 `status=input_error` 骨架并退出 0。本版修复表格 `found` 假阳性：契约/工单/结果/demo 文件不算材料，
   先按结构化命中（`{tid: {rows,columns}}` 或 `id/table_id==tid` 对象）再按子串兜底。
   随后 `material_extract.py` 落 `/app/work/material_extract.json`（表格逐字 + 段落清单）。
1. 对象分类（Stage 1）：按图内容本身分类——`photo`/`schematic` 只做定性描述并把定量记 `not_applicable`（不编数）；
   `plot` 进标定读数；表格对象逐字转录。有图时先跑 `img_probe.py` 取轴/刻度/色团锚点（可选 `--crop` 放大细读）。
2. 标定读数 / 表格转录（Stage 2a/2b）：数据图声明轴类型/刻度/单位/轴终点 `end`，两个已知刻度点标定像素→数据映射
   （`img_probe.json` 的 `axis_candidates`/`ticks_x_px`/`ticks_y_px` 作为像素锚点，`how` 写 `img_probe+vision`），
   每条系列至少首/中/尾 3 点，每条读数带 `units`/`approx`/`reading_error`/`how`/`source_locator`；
   表格对象**直接逐字誊写** `material_extract.json` 的 `tables[]`（`verbatim:true`），`missing_tables` 记 gaps 不构造。
3. 校验交付（Stage 3）：
   - `material_extract.py --claims /app/output/result.json --out /app/work/quote_check.json`：交付前把每条引文回证一遍，未命中的按 `prefix_hint` 修正或降级为 uncertainty。
   - `chart_check.py`：14 条业务闸门（对象全覆盖、状态诚实、plot 必有 axes、照片禁 readings、数值回证、图例-分类数、
     颜色映射、轴范围、图例逐字双向映射、单位量级一致、读数定位、表全量、inventory 一致），把校验三元组
     `{item, template_value, applied, match}` 与闸门四态（`enforced / skipped_not_provided / not_found / unreadable`）
     写回 `result.json.verification`，评分器不开附件即可核对；支持 `--ablate` 消融开关；
     非 approx 且无回证的读数=FAIL 并列入 `unbacked_readings`，approx 无回证的降级 `human_review`。
   - `schema_guard.py`：输出契约字段核对 + `claims[].evidence.quote` ≤40 字且必须在材料中逐字命中（抓编造引文）。
   - `metrics_embed.py`：把增益对照（五项指标两套数字 + 污染对照 + 像素双臂 + **边界自测** + 机制→指标映射 + 边界 + 失效条件）与效率计数
     回写到 `result.json.gain_evidence` / `efficiency`。
   - `gain_probe.py`（可选，仅当剩余预算 ≥40%）：纯标准库 PNG 编解码 → 同一张合成 PNG 上跑 full / degraded 两条读图管线，
     由独立裁判（第三份代码）打分；内置 8 类污染注入自测；**本版新增 `boundaries_selftest` 6 条真实子进程边界**
     （新工具正常/缺失输入/不造假 等），写进 `gain_evidence.boundaries_selftest` 与 `efficiency.boundaries_selftest_passed/total`。

**输入**：`/input/case.json`（工单 + `output_contract`）、`/input` 材料（`material.json`、`artifacts/*.png`、`task.md`）。
**输出**：`/app/output/result.json`（顶层 `case_id / status / status_reason / result / claims / uncertainties / changelog / verification / gain_evidence / efficiency`），
工作区产物 `workorder.json`、`material_extract.json`、`img_probe.json`、`quote_check.json`、`chart_check.json`、`metrics.json`。
**适用条件**：有图/表材料的科研文献阅读任务；零第三方依赖（Python 3.8+ 标准库）；无网络；示例经 `examples/` 合成夹具标「示意，非正式答案」。

**本次相对上一提交包（v2，attempt 171052，12-19，出分 62.0）的改动**
- 新增 `scripts/material_extract.py`：逐字抽表（不换算、空单元 `"missing"`、缺表列缺口）+ 段落索引 + 引文逐字回证（`--claims`，前缀容错、表格单元格归属）。
- 新增 `scripts/img_probe.py`：PNG 元数据/sha256/主色簇/高饱和色团/轴线与刻度像素坐标/启发式分类/可选 OCR/局部放大，解码失败只给元数据+原因，rc 恒 0。
- `build_workorder.py`：表格 `found` 假阳性修复（契约/demo 文件不算材料；结构化命中优先于子串；无声明图片时只列材料目录内图片）。
- `gain_probe.py`：新增 `boundaries_selftest` 6 条真实子进程边界；`metrics_embed.py` 将其写入 `gain_evidence`/`efficiency` 并更新边界与失效条件。
- `SKILL.md` 142 行（≤150）：接入两新命令（Stage 0/1/2a/2b/3），脚本定位改为 `/skills/weekly-skill/scripts` 优先 + 校验式回退。
- 文档/示例同步：README、SUBMISSION、`examples/material_extract.demo.json`、`examples/img_probe.demo.json`、重生成 `examples/example-result.json`、`resources/result-template.json`、worklog。

## 好效果：有无对比与可核验证据

以下数字全部来自本版 `submission/` 内**本地实跑**（`python3` 直接执行，产物在临时目录，未改随包示例）。

**1) 自检链（示意夹具，非正式案例成绩）**
| 步骤 | 命令 | 实测结果 |
|---|---|---|
| ① 工单+骨架 | `build_workorder.py --case examples/example-case.json --input-root examples ...` | `images=1 tables=1`，表格 `DEMO-P001` 命中 `material.json`（`match_kind=structured`）；提示 `artifacts/demo-fig1.png` 为示意占位缺失（按缺口处理），退出码 0 |
| ①b 逐字抽表+回证 | `material_extract.py --case examples/example-case.json --input-root examples --claims examples/example-result.json ...` | `status=ok tables 1/1 rows=2 cells=6 missing_cells=0 paragraphs=2 quotes 2/2`，`notes=[]`；材料文件只认 `fixture-chart.json`/`material.json`，退出码 0 |
| ② 结构守卫 | `schema_guard.py --result examples/example-result.json ...` | `verdict=pass`，`case_id=demo-chart-001` 契约完整，退出码 0 |
| ③ 业务闸门 | `chart_check.py --result examples/example-result.json --workorder ...` | `verdict=pass`；8 个闸门全 `enforced`；3 条近似读数无回证自动降级 `human_review`；退出码 0 |
| ④ 增益回写 | `metrics_embed.py ... --skills-dir .` | `verdict=pass`；checks_applied 14 vs 5（差 9）；`boundaries_selftest 6/6` 已写入 `result.json`，退出码 0 |
| ⑤ 边界自测 | `gain_probe.py --selftest --workdir /tmp/...` | `verdict=pass`，`delta_acc=0.8333`，`boundaries 6/6`（逐条见下） |
| ⑥ 图片探测 | `img_probe.py --image /tmp/w4/work/fixture-chart.png ...` | `decoded=true 900x620 RGB`，`bytes=5055`，`sha256=e2356797…`；`ticks_x=11`（`120,170,…,620`）、`ticks_y=7`（`60,130,…,480`）；`clouds=2`（红 `#d72828` / 蓝 `#143cc8`）；`class_guess=plot`；`tool_calls=8`；OCR `available=false`；退出码 0 |

**边界自测 6/6（`gain_probe.py --selftest`，真实子进程 + 合成夹具/合成材料）**
| id | 验证内容 | 实测 |
|---|---|---|
| B1 | img_probe 夹具 PNG：解码/尺寸/刻度/色团/轴线/分类 | `rc=0 decoded=True 900x620 ticks_x=11 ticks_y=7 clouds=2 x_span=[110, 621] guess=plot` |
| B2 | img_probe 元数据与真实文件一致 | `sha_match=True bytes=5055/5055` |
| B3 | material_extract 逐字抽表（含 `"missing"` 格、缺表列缺口） | columns/rows 精确、`missing_tables==["T-404"]`、`missing_cells==1`、`source_file=="material.json"` |
| B4 | 引文回证：真引文命中 / 编造引文不命中 | `found=[True, True, False]`，段落归属 `T-001#notes` |
| B5 | 缺失输入退出码恒 0 | `rc(img,mat,bw)=0,0,0`，`status(mat)=input_error`，骨架 `status=input_error` |
| B6 | 契约文件不算材料（无假阳性） | 仅 case.json 时 bw `found=False`、me `found=False`、`missing_tables==["T-999"]` |

**img_probe 解码变体实测（7 张，rc 全 0）**：`rgba/gray/palette/rgb16` 4 张 `decoded=true`；`inter.png` → `interlaced PNG unsupported (interlace=1)`；
`fake.jpg` → 非 PNG 说明；`trunc.png` → `IDAT inflate failed`；`counts decoded=4 unsupported_or_missing=3`。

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
- `img_probe.py` 的轴/刻度/色团是**像素线索**（启发式），不是自动读数；`material_extract.py` 只抽材料里**字面存在的原值**，
  不补造、不换算；两者都不能替代标定判读与人工复核。
- 提交历史：attempt 141374（12-04，格式被拒未计次）→ attempt 171052（12-19，v2，出分 62.0）→ 本包 v3；
  窗口内本题最高分 79.6667（12-19 白露霜 151455）。

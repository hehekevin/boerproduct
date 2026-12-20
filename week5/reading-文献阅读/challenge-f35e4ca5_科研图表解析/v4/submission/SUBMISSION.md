# 提交说明 — chart2data v4（科研图表解析）

> 版本定位：v4 是对 v2/v3 的**减法重构**。v2 与 v3 在同一 harness（workbuddy-agent + glm-5.3-flash）下连续两次得到 62.0，v3 相对 v2 新增的 2 个脚本（各 ~29KB）对总分没有产生可见变化。v4 把可机械化的部分彻底交给脚本，把 Agent 的预算留给「看实际像素判断图型 + 写有证据的结论」，并按题面修订 v2（照片/示意图不适用、未给像素的图注只列缺口）重排校验规则。

## 一、好任务

科研阅读的真实困难不是「读不懂」，而是**读得出但落不了账**：一张照片到底算不算定量对象、作者口述的「无显著差异」有没有报告误差、表里的 `missing` 能不能补零、正文每句结论对应哪一段哪一张表。学生的综述、研究者的复现、审稿人的核对，都要在这些边界上做判断——判断错了，结果就不可复核。

本题用 3 个固定科研案例（每个案例 = 1 张原图 + 全部字面原表 + 任务说明 + 证据范围），在相同输入下比较「基础 Agent」与「加载 Skill 的 Agent」：是否把图与表读成可复核的结构化结果、数值与表头是否与原图原表一致、每句结论能否指回原文段落与定位、未报告与不可读是否被明确列出。它值得做，因为「读图 + 读表 + 回证 + 标缺口」是科研阅读最高频、也最容易被一句「像总结的文字」糊弄过去的任务。

## 二、好作品

**怎么用**：把本目录装到 `/skills/weekly-skill/`，Agent 读 `SKILL.md` 按四步执行（一条命令出骨架 → 看图填图片对象 → 写 claims/uncertainties → 一条命令机检定稿）：

```bash
SK=/skills/weekly-skill/scripts
python3 "$SK/prepare.py" --case /input/case.json --input-root /input --out /app/work --result /app/output/result.json
# Step 1/2：看图填图片对象；写 claims 与 uncertainties
python3 "$SK/check.py" --result /app/output/result.json --case /input/case.json --work-dir /app/work --input-root /input --finalize
```

**关键流程与设计（相对 v3 的 10 处改动）**：

| # | 改动 | 为什么 |
|---|---|---|
| 1 | 脚本 7 → 2：`prepare.py`（工单 + 抽表 + 直接写骨架）、`check.py`（契约/语义/逐字回证机检 + 定稿） | 合并 build_workorder/material_extract/chart_check/schema_guard/metrics_embed 的有效部分；删除 img_probe、gain_probe |
| 2 | **表格由 prepare 确定性逐字写入 result.json**（status=parsed），Agent 不再誊写 | 表格是机械项；0 模型请求、100% 逐字；check 用 `tables.ref.json` 抓任何对 columns/rows 的改动 |
| 3 | `SKILL.md` 142 → 67 行，流程压成 4 步，协议 8 → 5 条 | 预算 64 请求 / 900 秒 / 16384 token 下，少步骤 = 少失败点 |
| 4 | 按图型分档：`photo`/`schematic` → `status=not_applicable` + `qualitative` + `visible_features`（或 `labels`）+ `readings=[]`；`plot` → axes + series + 读数（首/中/尾，带 approx/误差/来源） | 对齐题面修订 v2「必做对象是每例 1 张原图片及全部原表；照片/示意图没有相应定量对象时明确不适用」；公开示例 C01 必做图正是机械手照片/剖视示意 |
| 5 | claims 每条强制 `{claim_id, text, kind, paragraph_id, quote, condition, location}`；`kind` 增 `not_determinable`；finalize 自动补 `source_id`/`evidence` 别名 | 任务卡原文「每条主要结论附 paragraph_id、原文短引文和条件」；v3 缺 `condition`、paragraph_id 藏在嵌套 evidence 里 |
| 6 | `uncertainties` 四类数组 + 条目 `{item, where, why}` + `summary` 必填 | 固定条目结构便于评审逐条核对 |
| 7 | **status 由 `--finalize` 机械判定**：清单对象全部有结论→`answered`；仍有 `unprocessed`→`partial`+`status_reason`；因未给像素图注写 `partial` 的会被改回 `answered`，原说明挪进 `uncertainties.unreported` 留痕 | 对齐 scope.completion：`partial` 用于已给对象尚未解析，不暗示原论文未给图为缺项 |
| 8 | **删除增益层运行时自测**（gain_probe 消融双跑/污染反例/boundaries_selftest、metrics_embed），result.json 不再写 gain_evidence / efficiency 大字段 | v2/v3 带完整运行时增益证据仍同为 62.0，且该机制在 64 请求预算内占用响应；增益由平台白板对照产生，不靠自证堆字段 |
| 9 | 包体：20 文件 / 305KB → 10 文件 / 约 100KB；删除 examples 下 5 个 demo 文件与 references/rules.md | 只留 SKILL / README / SUBMISSION / worklog / GITHUB_URL + 2 脚本 + 3 个示例 |
| 10 | 保留不变的硬约束 | 退出码恒 0；不预置答案；不改题面；统一 python3；校验式脚本定位；`GITHUB_URL.txt` 第一行；SUBMISSION 三块 |

**适用条件**：案例输入为 `/input/case.json`（含 `organizer_supplied_scope`）+ 材料 JSON + 原图；表 id 或表结构在材料 JSON 中以 `paragraph_id/id` 对象或字典键形式出现；结果契约至少含 `case_id/status/result/claims/uncertainties`。

## 三、好效果

**v4 改动的直接收益（本地实测，全部退出码 0）**

1. **表格 0 误差、0 请求**：C01 形态演练（1 张照片 + 4 张字面表）中 `prepare.py` 一条命令把 4 张表逐字写入 `result.json`（含 `missing_cells=2` 的字面 `missing` 保留），图片对象保留 `unprocessed` 待解析；`check.py` 打分 `表逐字=enforced`。
2. **机检覆盖 30/30 项通过**：正例 3 项（prepare 骨架落盘、finalize → `verdict=pass status=answered` 且引文回证 2/2、8 个 gates 全 enforced、verification 嵌入）+ 负例 16 项（改表格单元 / 编造引文 / 删 condition / 照片写读数 / 删 axes / 引文超 40 字 / legend 不一致 / series 改名 / 轴去单位 / 行数删一行 / 缺读数单位 / approx 非布尔 / series 无读数 / `image_class` 仍为 unknown / 缺 uncertainties 子类 / claims 为空——**全部被准确报出**）+ 状态机 2 项（`answered` 但含 unprocessed → finalize 改 `partial`；因未给像素图注标 `partial` → finalize 改 `answered` 并留痕）+ 别名补齐 1 项 + 异常路径 4 项（参数写错 / result 缺失 / case 缺失落 input_error 骨架 / input_error 骨架检查 pass）+ 真实形态 4 项（图片 sha256 命中、paragraph_id 形态与 dict 键形态两种表都逐字抽取、找不到的表进 missing 不构造、浮点 `0.1→"0.1"`/`1e-05→"1e-05"`/`None→"missing"`）。
3. **C01 形态端到端**：prepare → 填 photo 对象 + 3 条 claims（含 1 条 `not_determinable`）+ uncertainties → finalize：`verdict=pass status=answered objects=5（parsed 4 / not_applicable 1）claims=3 引文回证=2/2`。

**与既往版本的关系（如实）**

| 版本 | 平台分（本队 xingyao） | 说明 |
|---|---|---|
| 第4期旧包（11-12，attempt 71328） | 72.3333 | harness=WorkBuddy、modelTag=unknown，非本期 harness，不构成可比基线 |
| v1（141374） | pending_review 0.0 | 未出分、未计次 |
| v2（171052） | 62.0（partial） | 5 脚本旧管线 |
| v3（172500） | 62.0（partial） | 相对 v2 加 2 个脚本 + 边界自测 6/6，总分零变化 |
| **v4** | **待提交** | 本版 |

- 平台不提供分项得分或运行回执（`/report` 404、`/scoring-log` 403，他人 attempt 的 raw-messages/bundle 不可读），因此 v4 **不宣称已证明提分**；v4 的改动依据是题面与 scope v2 的明文口径（表格逐字、claim 三件套、partial 语义、照片/示意图不适用）以及「v3 加脚本零变化」这一反证。
- 同题窗口参考（12-02 起 34 条）：均值 67.3，最高 79.6667；同 harness/model 全站 5 次：69.33 / 65.0 / 64.33 / 62.0 / 62.0（均值 64.5）。
- **诚实边界**：v4 不含运行时消融/污染反证（v2、v3 的实测记录见归档 `week5/reading-文献阅读/challenge-f35e4ca5_科研图表解析/v2`、`/v3`）；v4 的「效果」由本地机检与端到端演练证明，平台对照由组织方完成；`examples/` 为合成示意数据，**不是正式案例结果**。

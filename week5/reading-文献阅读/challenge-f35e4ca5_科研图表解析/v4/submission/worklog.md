# 第5期 科研图表解析（challenge-f35e4ca5）v4 开发记录

## 历史（平台分，本队 xingyao）

- v1（attempt 141374，12-04）：pending_review 0.0，未出分、未计次。
- v2（attempt 171052，12-19）：出分 **62.0**（outcome=partial，harbor_reward 0.62，trace_factor 1.0）；5 脚本旧管线（build_workorder / chart_check / schema_guard / material_extract / img_probe / metrics_embed / gain_probe）。
- v3（attempt 172500，12-20）：出分 **62.0**（与 v2 完全同分）。相对 v2 新增 material_extract.py（29KB）与 img_probe.py（29KB）、gain_probe 加 boundaries_selftest 6/6、SKILL 134→142 行，**总分零变化**。
- 参照：第4期旧包 attempt 71328（11-12）= 72.3333，harness=WorkBuddy、modelTag=unknown，非本期可比口径；同题窗口（12-02 起 n=34）均值 67.3、最高 79.6667；同 harness（workbuddy-agent + glm-5.3-flash）全站 5 次：69.33 / 65.0 / 64.33 / 62.0 / 62.0。

## v4 决策（用户确认 ①②③ 后实现）

- 读题面（task.md 101 行）与公开数据（example-input.json 的 output_contract / organizer_supplied_scope、output-contract.md）：必做对象 = 每例 1 张原图片 + 全部字面原表；照片/示意图没有定量对象时明确不适用；未给像素的其他图注只列缺口不构造；partial 仅用于已给对象尚未解析。
- 诊断 v2/v3 停在 62 的原因假设：SKILL 142 行 + 7 脚本，Agent 在 64 请求/900 秒内要跑 6-7 条命令、逐字誊写 4 张表；表格是机械项却由模型抄写。v3 加脚本零变化反证「加机制」无效，改做减法。
- 方案：脚本 7 → 2（prepare.py + check.py）；表格由 prepare 确定性逐字写入 result.json（0 模型请求）；SKILL 压到 ≤80 行（实际 67 行）四步流程；claims 补 condition / paragraph_id（对齐任务卡「每条主要结论附 paragraph_id、原文短引文和条件」）；status 由 finalize 按对象状态机械判定；按图型分档（photo/schematic→not_applicable+定性；plot→axes+readings）；删除增益层运行时自测（gain_probe / metrics_embed / img_probe）。
- 新建 v4/ 目录，不覆盖 v3；保留 SKILL frontmatter、退出码恒 0、不预置答案、不改题面、GITHUB_URL.txt、SUBMISSION 三块。

## 实现

- prepare.py（≈17KB）：读 case.json 的 organizer_supplied_scope（缺省时发现式扫描图片与带 id 的表）→ 扫 input-root 材料（排除 case/result/workorder 等契约文件，`_notice` 以「示意输出」开头的 JSON 也排除）→ 逐字抽表（兼容 paragraph_id/id 对象形态、{id: 表} 字典键形态、`table` 包裹、rows 为 dict/数组、float 用 repr、None/空串→missing）→ 直接写进 result.json 表格对象（status=parsed）；找不到的表 → status=unreadable + gaps + uncertainties.unreported；图片对象 status=unprocessed；写 work/workorder.json（images + sha256 实际值对照、tables 摘要、paragraphs 索引）与 work/tables.ref.json（表快照供 check 逐字比对）。
- check.py（≈20KB）：契约字段 / case_id / status 枚举与 status_reason；对象覆盖、重复、status 与 image_class 枚举；photo/schematic 禁止 readings、须 qualitative + visible_features（或 labels）；plot 须 axes（name/scale/units 或 unit_not_labeled）、series、legend 双向一致、readings（label「系列@x值」、units、approx 布尔、reading_error、how、source_locator、y）；表格 columns/rows 与 tables.ref.json 逐字一致（不一致给 diff 提示）；claims 七字段 + quote ≤40 字 + 材料原文/表格单元逐字回证 + paragraph_id 一致性 warning；uncertainties 四类 + summary；inventory 核对；--finalize 只做机械整理（补 source_id↔paragraph_id、quote↔evidence 别名；status 判定；重算 inventory；写回 verification）。退出码恒 0，宽松 argparse。
- SKILL.md：67 行（≤150 硬约束），5 条铁律 + 契约路径（校验式 SK 定位）+ 四步（Step 0 命令 / Step 1 图型规则 / Step 2 claims 与 uncertainties / Step 3 finalize）+ check 会抓的错 + 最小示例 + 已知限制。
- examples/：case.json（含 output_contract 与 scope，示意声明）、material.json（4 段：1 表 + 3 文本）、example-result.json（photo + plot + 1 表 + 3 claims + 4 类 uncertainties，全文标示意）。
- README.md（十节）、SUBMISSION.md（好任务/好作品/好效果 + 诚实边界）、GITHUB_URL.txt。

## 本地实测（全部退出码 0）

- 正例：prepare 在 examples 上 → images=2 tables=1/1（S01-P002 3 列×3 行 missing_cells=2 逐字写入）paragraphs=4；example-result.json 经 check --finalize → verdict=pass status=answered objects=3（parsed 2 / not_applicable 1）claims=3 引文回证=2/2 表逐字=enforced，8 个 gates 全 enforced。
- 骨架：prepare 落 skeleton 后 check（非 finalize）→ verdict=fail 仅 1 条「claims 为空」（无 output_contract 漏字段、无对象缺失误报）；finalize 保持 partial 并写 status_reason。
- 负例 16 项全部被 check 准确报出：改表格单元→表与原表不逐字一致；编造引文→无法在材料/表格中逐字回证；删 condition→缺 condition；照片写读数→写了 1 条 readings；删 axes→缺 axes 清单；引文 >40 字→quote 超过 40 字；legend 改一项→legend 与 series 不一致；series 改名→没有任何读数；轴去单位→缺 units；删一行→表与原表不逐字一致；读数缺 units；approx 非布尔；series 无读数；image_class 仍 unknown；缺 uncertainties 子类；claims 为空。
- 状态机：answered 但含 unprocessed → finalize 改 partial 并写「仍有 1 个已给对象未解析：S01-fig1」；因未给像素图注标 partial → finalize 改 answered，原说明挪进 uncertainties.unreported 留痕；claims 缺 source_id/quote 别名 → finalize 自动补（source_id=S01-P004）。
- 异常路径：check 参数写错 rc=0 且提示用法；result 不存在 rc=0 verdict=fail；case 不存在 prepare 落 input_error 骨架 rc=0，再经 check → verdict=pass。
- 真实形态：图片存在 + sha256 与声明一致命中；paragraph_id 形态表（C01-P003 inline rows/columns + caption）与 dict 键形态表（C01-P055）都逐字抽取；未找到的表（C01-P041/P044）进 missing_tables + unreported 不构造；段落索引含 C01-P003#caption、C01-P055#caption；浮点/空值 0.1→"0.1"、1e-05→"1e-05"、None→"missing"；无表 id 时发现式扫描可用。
- C01 形态端到端（1 照片 + 4 表）：Step 0 prepare → 4 表逐字写入（C01-P055 missing_cells=2）；填 photo 对象（not_applicable + qualitative + visible_features + labels + gaps）与 3 条 claims（含 1 条 not_determinable，引文含表单元「退火后」）+ 4 类 uncertainties；Step 3 finalize → verdict=pass status=answered（由 partial 改）objects=5（parsed 4 / not_applicable 1）claims=3 引文回证=2/2。自检脚本汇总 30/30 PASS。
- 包体：10 文件、约 100KB（100,986 B）、2 脚本（v3 为 20 文件、305KB、7 脚本）。

## 待办

- 待用户确认后提交一次（attempt 回执 used 预计 4/5，该题剩 1）；出分后回填台账（ledger.json / 第5期12月赛期得分统计.md / 第5期剩余额度清单.md / _meta/submission_log.md）。
- 提交前先 dry-run 核对 bundle 文件清单（不应含 __pycache__ 或二进制）。

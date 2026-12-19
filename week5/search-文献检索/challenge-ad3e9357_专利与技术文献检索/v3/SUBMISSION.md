# SUBMISSION — patent-search-verify v3（challenge-ad3e9357 专利与技术文献检索）

## 好任务

技术查新、专利研究和企业研发情报要在同一批材料里同时回答五件事：这件专利保护什么、和同族其他成员什么关系、
现在是否有效、同一技术主题还有谁在做、这些信息有没有权展示。现有 Agent 常把技术主题当关键词丢进通用搜索、
从网页摘要拼答案：公开号与授权号混用、优先权日与申请日混为一谈、关键词命中的不同专利当成同一族、
引用几年前转载页谎称"官方著录项"，遇到要登录的商业库直接尝试抓取。本题的价值就在于把这些"看起来完整但经不起回官方库核对"
的环节做成有口径、有证据、可被他人复跑的检索 Skill。

## 好作品

`patent-search-verify` 是面向**授权有限语料**的六脚本流水线（零第三方依赖、退出码恒 0，安装到 `/skills/weekly-skill`）：

1. `build_skeleton.py`：读 case 落骨架（含 output_contract 全字段）、保留候选正文与源定位，写 `work/ledger.json` 口径台账。
2. `extract_pdf.py`：纯标准库解析 USPTO 传真/论文 PDF 文本层（FlateDecode + Tj/TJ），逐页输出 `.txt` 供号码/权利要求版本逐字回证；
   无文本层的扫描件如实标 `no_text_layer`，不 OCR 编造。
3. `topic_search.py`：从研究问题抽中英关键词、IPC/CPC 分类号与主题短语，对每条候选判主题命中，写 `criteria_hit` 与逐字 `tech_points`，
   区分专利文献与技术文献的命中口径，未命中者给 exclude 候选。
4. `norm_family.py`：号码规范化为 `国家码+数字+种类码`；按事前声明口径（ledger `family_scope`，缺省 simple）用优先权/申请号键机械归并
   `family_groups[]`（`scope`、`exhaustive:false`、`family_scope_note`）；确定性筛选排序（label 层级 → relevance 层级 → confidence → item_id）。
5. 模型只做判断：逐条 label（keep/pending/exclude）、relevance、confidence；keep 条目写逐字 evidence（quote+location，含 claim 版本）
   与 `cross_refs`；keep 专利登记 `legal_status`（status/source/query_date/lag_note）并把来源登记进 `sources[]` 的 green/yellow/red 授权分级。
6. `verify_check.py`（8 项机械复算）+ `gain_probe.py`（正常 vs 退化双跑 + 污染反例）。

**v3 相对 v2 的增强**（紧扣题面新的来源范围说明：有限 6 条专利记录 + 3 份 USPTO 传真 + 对比论文 + 号码/主题查询 + 来源定位权利要求版本；
当前官方法律状态未知；观测到的链接不是穷尽同族、也不代表权利要求范围相同；WO 合并 OCR 边界保留）：

- 新增第 8 项校验 `source_scope_honesty`（始终开启）：必填 `result.source_scope_note`；有 `family_groups` 时必填
  `result.family_scope_note` 且每组须有 `scope`；材料含 OCR 时必填 `result.ocr_boundary_note`；keep 专利 `legal_status` 须有 `lag_note`，
  **无官方绿级来源（`official_current:true` 且 `boundary=green`）佐证时不得声称"当前有效/授权"**（必须写"快照转述/unknown"等限定语）。
- `norm_family.py` 新增 `--work-dir`，自动从 ledger 取 `family_scope` 写入每组 `scope` 并生成 `family_scope_note`（不再留空让模型漏填）。
- SKILL.md 新增「来源范围与诚实边界」一节：官方法律状态未知的写法、observed links 非穷尽同族/非等权项范围的声明、OCR 合并文本摘录标注与
  OCR 截断记 `missing_metadata`、权利要求版本写入 `evidence.location`、不跨版本拼接。
- 补齐题面要求的 `SUBMISSION.md`。

## 好效果

本地示例实测（2026-12-19，Windows / Python 3.13，合成示例 `examples/example-case.json`，号码/摘录均虚构，非正式答案）：

| 项 | v2 | v3 |
|---|---|---|
| build_skeleton | 骨架 + ledger + 6 候选 | 同（未回归） |
| topic_search | 命中 P02/P04/P05/P06，P03 miss→exclude 候选 | 同 |
| norm_family | 4/6 号码归一、1 族（P01,P02）、6 条排序；`scope` 留 `null`（模型易漏填） | 同 + `scope=simple`、`exhaustive:false`、自动写 `family_scope_note` |
| verify_check | 7 项 PASS | 8 项 PASS（含 `source_scope_honesty`）；未填来源边界字段时判 FAIL 并逐条指出 |
| gain_probe | 正常 7 项检查 vs 退化 2 项 | 正常 8 项 vs 退化 2 项；污染反例正常模式判 FAIL（6 条问题） |
| SUBMISSION.md | 缺 | 有 |

对照说明：以上为本地示例链自测与"校验层正常 vs 退化模式 + 污染副本"对照，**不等于**平台基础 Agent 与加载 Skill 的 Agent 的白板对照
（由平台在 3 个固定案例上生成）。边界：只检索给定材料、不做实时外部检索；法律状态仅登记快照转述；同族归并仅 observed links；
OCR 文本不作为官方文本层依据；`examples/` 为合成示意。

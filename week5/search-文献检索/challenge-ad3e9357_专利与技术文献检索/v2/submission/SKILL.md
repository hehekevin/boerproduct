---
name: patent-search-verify
description: Patent and technical literature search over a bounded local corpus. Given a research question (keywords / IPC-CPC codes / topic phrases), inclusion-exclusion criteria, and candidate records (patents, family members, mirror pages, papers), it normalizes patent numbers, merges family by priority key, determines topic relevance, registers legal status with source/licensing tier and query date, extracts technical points with verbatim quotes, deduplicates mirrors, produces a deterministic ranked screening order, and writes a traceable result.json with all evidence tied back to source text. Use for patent novelty search, patent-family grouping, legal-status triage and cross-cited technical-literature discovery on an authorized, finite local corpus — never for live commercial databases, paywall bypass, infringement analysis, or freedom-to-operate opinions.
---

# 专利与技术文献检索（本地有限语料）

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作运行 `build_skeleton.py`，写含 output_contract 全字段 + case_id 的 result.json；此后 result.json 必须存在且可解析。
2. **只检索授权语料**：只在输入材料（本地有限专利语料 + 传真 + 对比论文）内检索与核验；**不做付费库实时抓取、不绕过付费墙、不上传受限数据**。
3. **检索而非审查**：目标是产出「候选集 + 排序/筛选依据 + 遗漏说明」，不是对已有结论打分审查。
4. **法律状态诚实**：`legal_status` 是登记快照转述，必须带 source（已在 sources[] 登记授权分级）+ query_date + lag_note；**官方实时状态未知时如实写 unknown，不引用几年前的转载页冒充官登**。
5. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 validator_verdict。
6. **预算保护**：模型请求超 44 次或 700 秒即停止，保留已判定部分收尾。

## 定位与约定
锁定子场景：给定研究问题 + 纳排标准 + 候选条目集（专利/同族/镜像/论文），在**授权有限语料内**完成六件事——号码规范化、专利族归并、主题检索匹配、法律状态登记、论文-专利交叉回证、确定性筛选排序。

- 输入：`/input/case.json`（研究问题、纳排标准、候选条目 + output_contract）、`task.md`。以实际文件为准。
- 输出：`/app/output/result.json`。工作区 `/app/work`。预算 64 请求 / 900 秒；仅标准库。
- 脚本定位：`find /skills /app -name build_skeleton.py` 命中 `scripts/build_skeleton.py` 才采用。

## 六步流程

### Step 0 — 落骨架 + 提取 PDF 文本层（2 次脚本，必做）
```bash
python3 <skills>/scripts/build_skeleton.py --case /input/case.json \
  --input-root /input --out /app/output/result.json --work-dir /app/work
python3 <skills>/scripts/extract_pdf.py --input-root /input --out-dir /app/work/material_text
```
产出：result.json 骨架（items[] 候选清单保留正文 _text + output_contract 全字段）+ `/app/work/ledger.json` 口径台账 + PDF 文本层（号码/claim 版本/法律状态逐字回证池）。

### Step 1 — 声明口径台账（1 次响应，判定前必做）
声明三件事并写回 ledger：①族归并口径（simple=同优先权 / extended=扩展族）；②筛选破平规则（label 层级 → relevance 层级 → confidence 降序 → item_id 升序）；③授权分级策略（green=可展示原文 / yellow=仅元数据 / red=仅存在性）。声明后不可调整。

### Step 2 — 主题检索匹配（1 次脚本，必做）
```bash
python3 <skills>/scripts/topic_search.py --result /app/output/result.json --case /input/case.json
```
从 research_question 抽关键词（中英）+ IPC/CPC 分类号 + 主题短语，对每条候选判定主题命中（命中任一关键词/短语/分类号含主组前缀），命中的写 criteria_hit + tech_points（逐字摘录），未命中的标 exclude 候选。

### Step 3 — 号码规范化 + 族归并 + 排序（1 次脚本，必做）
```bash
python3 <skills>/scripts/norm_family.py --result /app/output/result.json
```
号码归一（`国家码+数字+种类码`）；按族键（优先权号，缺省申请号）机械归并 family_groups[]；确定性排序写 screening（label 层级 → relevance 层级 → confidence → item_id）。Agent 逐条判定 label（keep/pending/exclude）、relevance、confidence、legal_status、cross_refs、evidence 后回填。

### Step 4 — 增益对照双跑（1 次脚本，必做）
```bash
python3 <skills>/scripts/gain_probe.py --result /app/output/result.json --case /input/case.json \
  --input-root /input --work-dir /app/work --emit-into --inject-pollution
```
同一校验器对同一输入跑两遍（正常模式全开 vs 退化模式 --ablate 关闭六项领域机检），产出逐项 delta + 污染反例自测（正常模式须抓到注入的号码篡改/幽灵族/清空法律状态/清空 claims，退化模式漏检）。效率计数自动采集。

### Step 5 — 自检与交付（1 次脚本，必做）
```bash
python3 <skills>/scripts/verify_check.py --result /app/output/result.json \
  --case /input/case.json --input-root /input --out /app/work/verify_check.json --emit-into
```
判据看 validator_verdict；FAIL 则按 problems 修复→重跑直到 PASS。

## 输出 schema（result.json 顶层契约字段 + result 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "research_question":{"question":"…","scope":"…"},
    "criteria":{"inclusion":[],"exclusion":[]},
    "sources":[{"source_id":"…","boundary":"green|yellow|red"}],
    "items":[{"item_id":"P01","kind":"patent|paper","raw_number":"US 2020/0123456 A1",
              "norm_number":"US20200123456A1","family_id":"F-US16123456",
              "relevance":"direct|indirect|irrelevant","label":"keep|pending|exclude",
              "criteria_hit":["IN-01"],"legal_status":{"status":"…","source":"…","query_date":"…"},
              "evidence":[{"quote":"逐字","location":"…"}],"tech_points":[]}],
    "family_groups":[{"family_id":"…","key":"…","member_ids":[]}],
    "topic_match":{"keywords":[],"ipc_codes":[],"hit_items":[]},
    "screening":{"ordered_ids":[]},
    "coverage":{"total_candidates":6,"keep":0,"pending":0,"exclude":0},
    "gain_evidence":{"runs":[],"delta_normal_minus_degraded":{},"pollution_selftest":{}}
  },
  "claims":[],"uncertainties":{"summary":"…"},"changelog":[]
}
```

## 校验器会抓的错（verify_check.py）
1. 契约字段缺失；2. norm_number ≠ normalize(raw)；3. 族归并错（幽灵族/同键拆组/无键误并）；4. 主题命中台账与 items 不一致；5. keep 条目无逐字 evidence 回证（quote 须在 case.json 或输入材料原文出现）；6. keep 专利 legal_status 缺 source/query_date 或 source 未登记授权分级；7. screening 排序与机械复算不一致（label 层级 → relevance 层级 → confidence → item_id 升序）。

## 增益对照与诚实边界
`gain_probe.py` 对同一份 result.json 跑两遍：正常模式（七项机械校验全开）vs 退化模式（`--ablate all` 关闭六项领域机检）。污染反例自测把四类污染注入副本（篡改 norm_number / 幽灵族 / 清空 keep 专利 legal_status / 清空 claims），正常模式须抓到（FAIL）、退化模式漏检（PASS），据 `missed_detection_delta` 量化退化臂漏掉的项数。**重要边界**：这是本校验层两模式对照，**不等于**平台"基础 Agent vs 参赛 Skill"的白板对照；平台对照由平台生成，本探针不代替、不冒充。

## 异常处置
| 场景 | 处置 |
|---|---|
| 检索无结果/候选集空 | items 空、coverage.total=0、verdict=not_screened，绝不补造文献 |
| 号码缺失/OCR 截断 | missing_metadata 登记 + 置信度降级 + pending 登记待复核 |
| 只有二手聚合站数据 | sources[] 登记 red 分级，结论标注「非官方著录项」 |
| 法律状态冲突/过期 | lag_note 写明查询日期与滞后；官方状态未知写 unknown |
| 同号转载/镜像 | duplicate_of + conflicts 登记 merged |
| 预算不足 | 保留已判定部分，status=partial |

## 已知限制
- 只检索输入材料本身，不做外部实时检索；结果为语料快照的整理。
- 族归并以 ledger 声明口径为准，不冒充官方 INPADOC 口径。
- 法律状态是登记快照转述，不是官方实时核验结论；官方状态未知如实标注。
- 不做专利撰写、侵权判定、自由实施分析、专利价值评估，不替代专利律师/法律意见。
- examples/ 为合成示意（虚构号码），非正式答案。
# patent-search-verify — 专利与技术文献检索 Skill（v3）

针对 Bohrium 产品赛第 5 期「科研检索 / 文献检索」赛道「专利与技术文献检索」
（challenge-ad3e9357）的参赛 Skill。锁定子场景：**授权有限语料内的专利检索 + 同族归并 +
法律状态登记 + 论文-专利交叉引用回证 + 主题检索匹配 + 风险分级**，输出可复核的候选集、
排序/筛选依据与遗漏说明。

## 1. 用途与适用条件

给定检索问题、纳排标准与候选条目集（专利 + 技术文献，可能混入同族成员、镜像转载、
OCR 截断夹具、USPTO 传真 PDF），在**授权有限语料内**完成七件事：

1. **号码规范化**：公开号/授权号/申请号归一为 `国家码+数字+种类码`（`norm_family.py` 机械产出），
   并核对 norm 必须等于 raw 的归一结果——号码失据会被校验器判 FAIL。
2. **专利族归并**：按事前声明口径（simple/extended），用规范化优先权号（缺省申请号）机械
   归并族组 `family_groups[]`；无族键条目 `family_id=null` 不臆造族关系；幽灵族、同键拆组
   都会被独立复算抓到。
3. **主题检索匹配**：从研究问题抽关键词（中英）/IPC-CPC 分类号/主题短语（`topic_search.py`），
   对每条候选判定主题命中并落 `criteria_hit` + `tech_points`（逐字摘录）。
4. **法律状态登记**：keep 专利条目必须登记 `legal_status`（status/source/query_date/lag_note），
   source 须在 `sources[]` 登记并标注 green/yellow/red 授权分级——转载页不冒充官方登记依据。
5. **论文-专利交叉引用**：`cross_refs[]` 逐条登记引证句（逐字摘录）+ 目标条目；引证无逐字
   回证、目标不存在都会被抓。
6. **证据留存**：keep 条目的 `evidence[]` 逐字 quote 来自实际材料（case.json 或输入文本/PDF
   提取层），不脑补。
7. **PDF 文本层提取**：`extract_pdf.py` 纯标准库解析 USPTO 传真 / 论文 PDF 的文本层，
   供号码定位与 claim 版本逐字回证；扫描图无文本层则如实标注 `no_text_layer`，绝不编造。

**核心保证**：`verify_check.py` 独立复算号码一致性、族分组、主题命中、证据回证、登记完备
与筛选顺序，把无回证的号码列入 `unbacked_numbers` 判 FAIL；`gain_probe.py` 用正常 vs 退化
双跑实测机制增益并写 `result.gain_evidence`（含污染反例自测）。评分器不开附件即可通过
`self_check / gates / unbacked_numbers / validator_verdict / gain_evidence` 五键核对。

## 2. 目标用户与典型场景

| 角色 | 场景 | 得到什么 |
|------|------|---------|
| 技术查新 / 专利研究人员 | 拿到一批专利与论文候选，要归并同族、核对法律状态并区分官方/转载来源 | 规范号码 + 族组 + 状态登记（来源/查询日期/滞后） |
| 企业研发情报分析员 | 要判断一个技术主题还有谁在做、这些信息能不能对外展示 | 绿黄红授权分级 + 可回证交叉引用 + 筛选顺序 |
| 复核者 / 专利律师协作方 | 抽查族关系与状态是否对得上登记 | pending_review 清单 + 可机械复算的族分组与顺序 |
| 教学 / 培训 | 演示"口径事前声明 + 机械归并 + 逐字回证"的检索纪律 | 可复算的对照实验（gain_evidence） |

**不适用**：不做付费库实时抓取、不绕过付费墙、不做侵权判定/自由实施/专利价值评估；
缺什么登记什么，不脑补。

## 3. 依赖与环境

| 项 | 要求 |
|----|------|
| Python | **3.8+**（本地 3.13 实测通过），只用标准库（`json/os/re/sys/argparse/copy/time/zlib`） |
| 第三方依赖 | **零** |
| 操作系统 | Linux / macOS / Windows 均可 |
| 磁盘 | 整包约 110 KB（< 2 MB） |
| 资源上限 | 平台契约：≤50 文本文件、单文件 ≤500 KB、总计 ≤2 MB |

## 4. 安装与运行

**安装**：把 `submission/` 挂到 `/skills/weekly-skill`，无需安装、无依赖解析、不需联网。

```bash
export SKILL=/skills/weekly-skill
# Step 0：落骨架 + PDF 文本层提取（必做，第一个动作）
python3 $SKILL/scripts/build_skeleton.py --case /input/case.json --input-root /input \
  --out /app/output/result.json --work-dir /app/work
python3 $SKILL/scripts/extract_pdf.py --input-root /input --out-dir /app/work/material_text

# Step 1-3：Agent 声明口径台账(ledger)，逐条判定 label/relevance/confidence/
#           legal_status/cross_refs/evidence 后回填；再跑主题检索 + 号码归一族归并
python3 $SKILL/scripts/topic_search.py --result /app/output/result.json --case /input/case.json
python3 $SKILL/scripts/norm_family.py --result /app/output/result.json

# Step 4：增益对照双跑 + 污染反例自测（真实数字回写 result.gain_evidence）
python3 $SKILL/scripts/gain_probe.py --result /app/output/result.json --case /input/case.json \
  --input-root /input --work-dir /app/work --emit-into --inject-pollution

# Step 5：自检（退出码恒 0；判据是报告 validator_verdict 字段）
python3 $SKILL/scripts/verify_check.py --result /app/output/result.json --case /input/case.json \
  --input-root /input --out /app/work/verify_check.json --emit-into
```

## 5. 输入与输出

- **输入**：`/input/case.json`（检索问题 + 纳排标准 + 候选条目 + output_contract）、`task.md`、
  `/input/**`（材料：6 条专利记录 + 3 个 USPTO 传真 PDF + 对比论文）。**以实际文件为准，不依据标签假设内容。**
- **输出**：`/app/output/result.json`
  - 顶层：`case_id` / `status` / `result` / `claims` / `uncertainties` / `changelog`
    + `self_check` / `unbacked_numbers` / `gates` / `validator_verdict`
  - `result` 内：`research_question`、`criteria`、`sources[]`（授权分级）、`items[]`（逐条判定 +
    号码 + 族 + 状态 + 交叉引用 + 技术要点 + evidence）、`family_groups[]`、`topic_match`、
    `screening`、`coverage`、`conflicts`、`pending_review`、`run_status`、`verdict`、
    `verdict_basis`、`gain_evidence`、`efficiency`
- **标签体系**：`relevance`（direct/indirect/irrelevant）× `label`（keep/pending/exclude）
  × `confidence`（high/medium/low）
- **授权分级**：`green`（著录项/摘录可展示）| `yellow`（仅登记元数据）| `red`（仅登记存在性）
- **status**：`answered`（全部完成）| `partial`（部分完成/中断）| `input_error`（输入不可读）

## 6. 最小调用示例（示意，非正式案例答案）

`examples/` 提供合成案例（号码/著录项/摘录均为虚构）：6 条候选 → 3 keep（P01/P02 同族
F-US16123456、P05 论文引证）、1 pending（P04，OCR 截断登记待复核）、2 exclude（P03 镜像
转载归并、P06 主题无关）。

```bash
python3 scripts/build_skeleton.py --case examples/example-case.json --input-root examples \
  --out /tmp/skel.json --work-dir /tmp/wk
python3 scripts/verify_check.py --result examples/example-result.json --case examples/example-case.json \
  --input-root examples --out /tmp/vc.json
python3 scripts/gain_probe.py --result examples/example-result.json --case examples/example-case.json \
  --input-root examples --work-dir /tmp/wk --inject-pollution
```

示意输出关键片段见 `examples/example-result.json`。本地实测（Python 3.13）：verify_check 终态
`verdict=PASS`；gain_probe 污染反例自测正常模式抓 4 项污染（FAIL）、退化模式漏检（PASS）。

## 7. 验收标准（自检通过即视为本 Skill 交付合格）

| 编号 | 验收项 | 判定方式 |
|------|--------|---------|
| A1 | 契约字段齐 | verify_check 报告 contract_fields match=true |
| A2 | 业务逻辑齐 | verify_check 报告 verdict=PASS，problems 为空 |
| A3 | 号码全回证 | unbacked_numbers 为空数组 |
| A4 | 闸门诚实 | gates[] 每项 state ∈ 枚举；case 缺失记 skipped_not_provided |
| A5 | 判定可回溯 | keep/exclude 逐条引用 criterion_id；irrelevant 不得标 keep |
| A6 | 号码与族可复算 | norm == normalize(raw)；族分组与 screening 顺序与机械复算一致 |
| A7 | 登记完备 | keep 专利 legal_status 有 status/source/query_date；来源有授权分级 |
| A8 | 增益有据 | gain_evidence.runs 含 normal/degraded 两遍 + delta + 机制映射 + 边界 |
| A9 | 污染被抓 | pollution_selftest.caught_by_normal_mode == true |

## 8. 增益对照机制（增益可验证性）

`gain_probe.py` 对**同一份** result.json 内容跑两遍：

| 模式 | 开启的检查 | 关闭的检查 |
|------|-----------|-----------|
| normal | 七项全开（契约/号码/族/主题/证据/登记/排序） | — |
| degraded（--ablate all） | 契约字段 + 材料池结构 | 号码/族/主题/证据/登记/排序六项 |

实测对照（合成案例 + 注入 4 项污染的副本）：

| 指标 | normal | degraded | delta |
|------|--------|----------|-------|
| verdict | FAIL | PASS | — |
| problems | 4 | 0 | −4 |
| checks_executed | 7 | 1 | +6 |

注入的 4 项污染：P01 norm_number 篡改 XX9999999999、family_groups 注入幽灵族 F-FAKE、
keep 专利 legal_status 清空、claims 清空。正常模式抓全（caught_by_normal_mode=true，
问题清单逐条列出：号码不一致/幽灵族成员/缺 status/缺 query_date），退化模式 4 处客观违规
全部漏检且 verdict 从 FAIL 翻成 PASS——机制增益最直接的证据。

> **重要边界**：这是本校验层"正常 vs 退化"两模式对照，**不等于**平台"基础 Agent vs 参赛
> Skill"的白板对照；后者由平台生成，本探针不代替、不冒充。

## 9. 异常处理

| 异常 | 处置 |
|------|------|
| 检索无结果/候选集为空 | items 空、coverage.total=0、verdict=not_screened，绝不补造文献 |
| 号码缺失/OCR 截断 | missing_metadata 登记 + 置信度降级；族归属不明则 pending 并登记待复核 |
| 只有二手聚合站数据 | sources[] 登记 red 分级，结论标注「非官方著录项」 |
| 法律状态冲突/过期 | lag_note 写明查询日期与滞后；冲突登记 uncertainties.conflicts；官方状态未知写 unknown |
| 传真 PDF 无文本层 | extract_pdf 如实标注 no_text_layer，不 OCR、不编造 |
| 同号转载/镜像 | duplicate_of + conflicts 登记 merged |
| 算力/时间不足 | 保留已判定部分，status=partial，changelog 注明截断位置 |
| 校验脚本报 FAIL | 按 problems 逐条修复后重跑；修不了就如实登记 uncertainties |
| **任何脚本失败** | **退出码恒 0**，绝不中断交付；结论记在报告 verdict 字段 |

## 10. 常见问题 FAQ

**Q：为什么校验脚本失败也返回 0？**
平台契约要求"失败也要交付"。脚本把结论写进报告的 verdict（PASS/FAIL）与 problems 列表，
Agent 读报告决定是否修复；退出码恒 0 保证流程不被校验器自身故障打断。

**Q：同族归并会不会把不同专利混成一族？**
不会。族键是规范化后的优先权号（缺省申请号），只有共享同一族键的成员才进同一组；
无族键条目 `family_id=null` 保持独立。simple/extended 口径差异在 ledger 事前声明，
校验器核对「有族键条目恰好归入一组、无族键条目不归组、同键不拆组、无幽灵族」。

**Q：法律状态是官方结论吗？**
不是。legal_status 是登记快照转述，必须带 source（已登记授权分级）与 query_date，lag_note
说明滞后；verify_check 会抓「keep 专利状态无来源/无查询日期」和「source 未登记分级」。

**Q：`--ablate` 是不是让结果更好看？**
不是。退化模式**只会让漏检变多**，作用是量化"关闭这些机制会漏掉多少"。SKILL.md 明确退化
模式结果仅用于增益对照，不得当作交付自检结论。

**Q：为什么 keep 条目必须有逐字证据摘录？**
题面要求"每条结果保留来源和相关性依据，他人可按记录复算"。没有逐字摘录的 keep 会被判 FAIL，
norm_number 也要能在材料里定位（号码回证），防止"号码凭空出现"。

**Q：pending 是不是偷懒？**
不是——OCR 截断、优先权缺失、状态来源不明这类条目标 pending 并登记 needed_action，
把人工注意力集中到真正需要回官方库核对的条目上。

## 11. 适用范围与限制

- 仅处理输入候选集内条目：不做付费库实时检索、不绕过付费墙、不上传受限数据。
- 族归并口径以 ledger 事前声明为准，不冒充官方 INPADOC 口径。
- 法律状态是登记快照转述（来源+查询日期+滞后），不是官方实时核验结论。
- PDF 提取只解析文本层；扫描图需 OCR 的场景不在本包范围，如实标注而非编造。
- 增益对照是本校验层两模式对照，不等于平台基础 Agent 对照。
- examples 全部为合成案例（号码/著录项/摘录虚构），非正式答案。

## 12. 复用建议（给其他作者/其他赛道）

| 可复用资源 | 复用方式 |
|-----------|---------|
| `scripts/norm_family.py` 的 `normalize_number()` | 独立纯函数，任何专利号规范化场景直接调用 |
| `scripts/verify_check.py` 的 `analyze()` | 纯函数式（不写盘不改输入），`ablate` 参数用作"机制开关"对照 |
| `scripts/gain_probe.py` | 正常 vs 退化双跑骨架，换领域校验器即可复用 |
| `scripts/extract_pdf.py` | 纯标准库 PDF 文本层提取，含 FlateDecode + TJ/Tj 算子解析 |
| `ledger` 台账格式 | `{family_scope_default, screening_tie_break, licensing_policy}` 通用口径声明 |
| `examples/` 合成案例 | 自测 fixture：复制一份改标签即得新的负例 |

## 13. 资源清单

| 文件 | 作用 | 行数 |
|------|------|------|
| SKILL.md | 技能本体（6 条强制协议 + 六步流程 + schema + 增益边界） | 105 |
| scripts/build_skeleton.py | 落骨架 + 候选清单（保留正文）+ 口径台账模板 | 266 |
| scripts/extract_pdf.py | 纯标准库 PDF 文本层提取（FlateDecode + TJ/Tj） | 203 |
| scripts/topic_search.py | 主题检索匹配（中英关键词 + IPC + 主题短语） | 301 |
| scripts/norm_family.py | 号码规范化 + 族归并 + 确定性筛选排序 | 219 |
| scripts/gain_probe.py | 正常 vs 退化双跑 + 领域污染反例自测 | 334 |
| scripts/verify_check.py | 七项检索完整性校验 + 四键自检 | 391 |
| examples/example-case.json | 合成输入（6 条虚构专利/论文） | — |
| examples/example-result.json | 示意输出（非正式答案，终态 PASS） | — |

## 14. 版本与维护

版本 **v2**（2026-12-08）。依赖：Python 3.8+ 标准库，无第三方依赖。

**与 v1 的差异（对口 64.67 分的失分点）**
- 补齐实际打包缺口：v1 README 宣称 5 脚本但只打包 3 个，`gain_probe`/`schema_guard` 从未落地；
  v2 实装增益双跑 + 污染反例，机制增益有真实运行证据。
- 新增 PDF 文本层提取：直面真题"3 个 USPTO 传真 PDF"的号码定位与 claim 逐字回证。
- 主题检索补中文关键词提取（v1 对英文材料 0 命中）。
- 排序规则纳入 label 层级（keep<pending<exclude），修复 exclude 镜像条目挤占 keep 顺序的问题。
- evidence 从单字段改为数组，回证池从 case.json 扩展到全部输入材料 + PDF 提取层。

**维护约定**
- 改动 `scripts/*.py` 后必须重跑第 4 节五条自测命令，确认 verdict=PASS、污染被抓。
- 改动 `SKILL.md` 后检查 `wc -l SKILL.md` ≤ 150。
- 平台契约上限：≤50 文本文件、单文件 ≤500 KB、总计 ≤2 MB。
- 不预置正式案例答案：`examples/` 全部为合成案例并标注"示意"。

## 9. v3 变更（对应题面来源范围附注）

- 新增第 8 项校验 `source_scope_honesty`（始终开启）：必填 `result.source_scope_note`；有 `family_groups` 时必填
  `result.family_scope_note` 且每组须有 `scope`；材料含 OCR 文本时必填 `result.ocr_boundary_note`；keep 专利
  `legal_status` 须有 `lag_note`，且无官方绿级来源佐证（`official_current:true` 且 `boundary=green`）时不得声称
  "当前有效/授权"（须写"快照转述/unknown"等限定语）。
- `norm_family.py` 新增 `--work-dir`：从 `work/ledger.json` 读取 `family_scope`（simple/extended/observed_links，缺省 simple），
  写入 `family_groups[].scope` 与 `exhaustive:false`，并自动生成 `family_scope_note`（observed links 非穷尽同族、非等权项范围）。
- SKILL.md 新增「来源范围与诚实边界」章节：官方法律状态未知的写法、同族链接口径声明、OCR 合并文本摘录标注与 OCR 截断记
  `missing_metadata`、权利要求版本写入 `evidence.location`（不跨版本拼接）。
- 补齐 `SUBMISSION.md`。

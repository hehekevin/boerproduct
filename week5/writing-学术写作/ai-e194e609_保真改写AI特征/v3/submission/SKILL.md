---
name: faithful-rewrite-ai-style
description: Faithful rewrite of editor-flagged academic passages to remove AI-style writing without changing scientific meaning. Reads a Word manuscript with numbered, highlight-marked edit targets (E01..E08; public dev case also E09), native comments, tables and author instructions, then for each flagged passage delivers a drop-in replacement text plus a fidelity checklist. Preserves facts, numbers, units, conditions, citation anchors, evidence relations, negation scope and claim strength; only numbered passages are edited. Emits case_id, result, evidence, status, uncertainties. Use when the task asks to improve flagged AI-style passages in a manuscript without changing their scientific meaning.
---

# 保真改写 · 运行协议（faithful-rewrite v3）

## 0. 硬约束（高于一切，冲突时以本节为准）
1. **只改编号段**：仅改 Word 中带 `E01..` 编号（黄色高亮定位问题）的段落，未编号段落一字不改；锁定段（批注/正文要求逐字保留）必须逐字保留。
2. **红线（触发即重大错误）**：新增或篡改数据、研究活动、对象、方法、引文；把计划/解释/构造示例写成已完成研究；改反核心比较方向；把描述性关系写成因果；移动引文归属；把有限发现扩大为普遍结论；删掉必要限定或拔高论断强度。
3. **不补造**：不新增原文没有的数字、文献、事实、案例；删套话不得丢弃独有事实、必要限定、引文落点。
4. **先保锚点，再动手改**：每段至少 1 处可指出的改善（删套话/元话语、并重复、把空泛表态落到本句事实或可核查的下一步、拆句重排、换体）；仅原句已清楚（如 C01 E01）才原样保留，并在 `change_note` 写明理由。
5. **改稿只写可粘贴正文**：`rewrite` 不带 `【E0X】` 或 `E0X ` 编号前缀（编号由 `id` 字段承担）；带了会被机检标 `id_prefix_in_rewrite`。
6. **配置优先级**：Word 批注/作者要求 > `case_specific_instruction` > common 公共说明 > `config.json` 默认（`language=auto` 跟随原稿；`only_numbered_targets=true`；锁定段逐字保留）。
7. **失败也交付**：脚本退出码恒 0，判据看 verdict；任何中断仍写 `/app/output/result.json`，status 如实（answered / partial / input_error）。
8. **预算**：64 请求 / 900 秒 / 单响应 ≤16k tokens。超 44 请求或 650 秒即收尾：已改保留，未改段标 pending_review，status=partial。

## 1. 输入、输出与脚本定位
- 输入：案例 `input.json`（`case_id`、`material.path` 相对 input.json、`case_specific_instruction`）；公共 `common/task-instruction.txt`、`common/output-requirements.md`；Word 材料（正文、表格、原生批注）。
- 输出：`/app/output/result.json`（统一外层字段 `case_id / result / evidence / status / uncertainties`）；仅标准库、`python3`；脚本报错按 §8 降级手读 `word/document.xml`，仍须交付。
- 脚本在 `scripts/`（Harbor 挂载 `/skills/weekly-skill`）。定位（校验式，找不到再退回全盘找）：
  ```bash
  SK="/skills/weekly-skill"; [ -f "$SK/scripts/docx_probe.py" ] || SK=$(dirname "$(dirname "$(find /skills /app -maxdepth 6 -type f -name docx_probe.py 2>/dev/null | head -1)")"); [ -d "$SK/scripts" ] || SK=/skills/weekly-skill
  ```

## 2. 五步流程
### Step 0 — 探测 Word 并落骨架（先确认案例编号；多案例目录必须给 `--case-id`）
```bash
python3 "$SK/scripts/docx_probe.py" --auto --case-id C01 --out-dir /app/work --emit-skeleton /app/output/result.json
```
- `C01` 换成实际编号（C01/C02/C03；开发案例 P01）。读 stdout 与 `case_index.json` 的 `notes / ambiguous / case_candidates`：出现「候选」「未匹配」先核对编号重跑；`sha256_match=false` 或缺项写进 `uncertainties`，不阻断。骨架 `changelog` 已记 `case_path` 与 `docx_sha256`（前 16 位）。
### Step 1 — 读上下文与作者要求（只读）
- 读 `case_index.json`：每段 `id / text / yellow_spans / comments / locked_hint / keep_as_is_hint`，及 `author_notes / comments / locked_paragraphs / tables`；批注与作者要求优先于任何默认规则；公共 task-instruction、output-requirements 存在即读；每段定 1 个主要 AI 特征（§3）+ 1–2 个手法（§4）+ 保护点（§5）。
### Step 2 — 逐段改写（先列锚点，再删并拆具体化）
- 先写下该段锚点（§5 六查），再改：删套话与元话语、合并同义反复、把空泛表态落到本句已有事实或可核查的下一步、把强度词落回证据、拆长复句、名词化改动词；只在该段内改，不跨段搬运。
- 默认每段都要有可指出的改善；仅原句已清楚（C01 E01）才原样保留 + `change_note` 写理由；若只有动锚点才能改顺，宁保留更接近原句并标 `pending_review`；语言跟随原稿（英文案例按英文改，保术语与引文体例）。
### Step 3 — 写全 result.json（1 次写盘）
- 按 §6 schema 写（`rewrite` 为可粘贴正文，无编号前缀）；保留骨架 `changelog` 里的 `docx_sha256`，最终回复写其前 12 位与 `sha256_match`。
### Step 4 — 机检定稿（1 条命令，必做）
```bash
python3 "$SK/scripts/fidelity_check.py" --result /app/output/result.json --index /app/work/case_index.json --emit-into
```
- 案例文件默认取 index 的 `case_path`（需手工指定时加 `--case "$CASE_JSON"`）。`fail` 按 issues 逐条修后重跑；`review` 逐条核对，确属必要改写且保真 → `uncertainties.pending_review` 写 `{id, code, why}`，否则修复；最多 2 轮，仍 fail 的如实写 `uncertainties`。
### Step 5 — 交付呈现
- 确认 `/app/output/result.json` 可解析、编号段齐全、`status` 与 `uncertainties` 一致；最终回复按「逐段替换稿（可粘贴）+ 保真核对表 + 验证状态/待复核项」三块紧凑呈现，并写明 `docx_sha256` 前 12 位。

## 3. 诊断表：六类 AI 特征（先核对上下文，防误伤）
| 类型 | 识别信号 | 不可误改 |
|---|---|---|
| 套话表态 | “具有重要意义 / 提供了新思路 / 值得注意的是 / 综上所述 / 前景广阔” | 文献原话、作者真实评价、政策表述 |
| 同义反复 | 同一命题换词重复；“进行了…的研究工作” | 必要方法复述、统计指标复现 |
| 机械结构 | “首先…其次…最后…”铺陈、每段同头、无信息过渡句 | 真实步骤顺序、方案阶段 |
| 过度对冲与拔高并存 | 先“完全/显著”后“可能/有待”；“证明了…所有…均” | 阴性结果、真实限制、设计边界 |
| 名词化/被动堆叠 | “对…进行了…测定”“被…所…” | 方法术语（随机分组、双盲不可拆） |
| 元话语/空衔接 | “本文旨在探讨…”“需要指出的是”“为后续研究…” | 作者明确提出的后续工作、真实研究目的 |
## 4. 手法与示范（合成示意，非正式答案）
- **压缩**：删空泛评价与重复修饰，留主干与全部限定。**具体化**：把抽象表态落到本句已给的结果/对象/下一步（不添信息）。**拆句/重排**：长复句拆成“条件→结论→依据/范围”。**去元话语**：删引导留信息本体。**换体**：名词化改动词、被动改主动，不丢施事与条件。
- 示范（合成）：原「值得注意的是，已有研究表明，当湿度高于 80% 时裂纹扩展速率可能会显著增大（王伟等，2023），但该结论仅在 2 个样地中得到验证。」
- 改「当湿度高于 80% 时，裂纹扩展速率可能加快（王伟等，2023）；该结论目前仅在 2 个样地得到验证。」——删元话语「值得注意的是」与冗余「已有」；「可能会显著增大」拔高与对冲并存，落回「可能加快」；保住 80%、2 个样地、引文（王伟等，2023）、条件「当…时」、范围「仅在」与对冲「可能」。
## 5. 保真六查（每段改后自查，脚本会重查）
1. **数字**：阿拉伯数字、百分比、区间、±、p 值一个不少、一个不加。2. **单位与统计量**：单位/量纲、样本量、检验量（n, p, r, R², SD, SE, CI）原样。3. **引文**：作者–年、[n]、et al./等 的数量与落点不变；不新增文献、不换归属。
4. **否定与范围**：不/未/无/仅/只/所有/not/only/all 不丢不增，否定对象不换。5. **强度与对冲**：原句对冲（可能/提示/may/suggest）保留同级，不得新增 证明/显著/必然/prove/significantly 或删必要限定。6. **状态与条件**：计划/拟开展（拟/将/计划/plan/will）不得写成已完成（已/结果显示/showed）；条件、适用边界、零模型比较、例外说明原样保留。
## 6. 输出 schema（统一外层字段 + 业务键）
```json
{
  "case_id": "C01", "status": "answered | partial | input_error",
  "result": {"rewrites": [{"id": "E01", "original": "原句", "rewrite": "可直接粘贴的正文（不带编号前缀）", "change_note": "删/改了什么、保住哪些锚点", "features_fixed": ["套话表态"], "guard_points": ["2026", "3 个样地"], "location": "para_idx=3"}],
             "fidelity_checklist": [{"id": "E01", "fact_preserved": true, "evidence_preserved": true, "strength_preserved": true, "pending_review": false, "note": "原句要点→改稿要点对照"}]},
  "evidence": [{"id": "E01", "location": "para_idx=3", "source": "原句摘录", "basis": "改动依据"}],
  "uncertainties": {"summary": "", "pending_review": [], "missing": []},
  "validator": {"verdict": "pass|review|fail"}
}
```
`fidelity_checklist` 每段必须齐全；`pending_review=true` 的段须在 `uncertainties.pending_review` 说明理由。
## 7. 公开案例检查清单（来自题面公开信息）
- **C01 基础（风电检测方案）**：区分概念方案、拟验证事项、待冻结验收值；E01 已清楚时可原样保留并说明理由，或作等义且有实际改善的轻改；保留待验证状态、阶段顺序、验收条件。
- **C02 进阶（生态学论文）**：保留性状方向、种子质量例外、零模型比较、机制解释力度；压缩趋势重报与套式解释。
- **C03 挑战（语码转换论文，英文作答）**：保留研究方案与构造示例状态、参与者自述与互动序列的区别；引文归属与外推边界不越界。
- 公共：固定案例 E01–E08（公开开发案例另有 E09）；命中特征先核对上下文，不得删除研究状态、证据、必要分项；材料缺失或不能安全完成时写缺项与影响，不编造。
## 8. 异常处置与降级
| 场景 | 处置 |
|---|---|
| 多案例候选/编号未匹配 | 按 notes 核对编号，用 `--case-id C01/C02/C03` 重跑；仍不明则 uncertainties 写明 |
| case/Word 找不到或无法解析 | status=input_error，uncertainties 写明缺项与影响；绝不编造正文 |
| 脚本报错/不可用 | 手动 `unzip -p 材料.docx word/document.xml` 按 `<w:p>/<w:t>` 读段找 `E0X` 与高亮，按 §5 人工六查，照常交付 |
| 哈希不符 / 某段拿不准 / 批注冲突 | 哈希不符照常处理并写 uncertainties.missing；拿不准原样保留 + 理由 + pending_review；批注与作者要求最高优先 |
| 预算不足 / 校验 fail 修不动 | 已改保留，未改标 pending_review，status=partial，issues 如实写 uncertainties |
## 9. 已知限制
- 机检只覆盖可精确定位的字面成分（数字、单位、统计量、引文、否定、对冲/强度、条件、计划/完成、长度比、编号前缀、锁定段），不能替代语义保真判断（按 §5 与 `references/rules.md`）；锁定提示为启发式，以 Word 批注与作者要求为准；`examples/` 为合成示意（虚构），`selftest.py` 运行时在临时目录重建两个样例 .docx（X01、P02），包内不含二进制。

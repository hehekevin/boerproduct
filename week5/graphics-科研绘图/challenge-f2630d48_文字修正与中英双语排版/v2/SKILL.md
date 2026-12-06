---
name: label-fix-bilingual-layout
description: Deterministic text-label correction with bilingual (CN-EN) layout in a scientific figure. Reads the case's label corrections (target labels, exact replacement text, confirmed CN-EN mapping) and the required output language version, deterministically rewrites each label's <text> to the exact corrected text with correct spelling/symbols/units, and lays out short-to-long or bilingual labels with adaptive font size and non-overlapping line spacing. Keeps non-target graphics and relations unchanged. Emits the corrected figure (SVG, editable), a label verification result, and a result.json satisfying the output_contract. Use when the task asks to correct figure text labels and produce the required language version while preserving the underlying graphics.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，暂无法产出填 unknown/[]，status=partial）。
2. **文字以输入为准**：替换文字、术语中英对照、目标语言版本**全部由输入给定**，不擅自翻译术语、不擅自改语言版本。
3. **不删科学限定语**：不得为缩短文字而删掉科学限定语；不得因提示词用中文就擅自把要求英文的图改成中文。
4. **非目标内容不变**：除目标文字标签外，图形结构、颜色、指示关系保持原样。
5. **确定性文字重绘，不靠现场生图**：把每个目标标签的 <text> 精确写入 correct_text，双语时渲染中英两行并自适应字号，标签竖排间隔避免重叠。沙箱无常驻生图模型，靠脚本确定性产出才可复现、可机械验证「文字精确 + 语言版本 + 排版不重叠」。
6. **图稿自检**：对生成的 SVG 图稿本身做取证（文字精确、语言版本、排版无重叠、纯矢量无位图），结果写 compliance_checks。
7. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。

## 定位与约定
锁定子场景：给定一张科研图 + 目标标签位置 + 准确替换文字/中英对照表 + 字体要求，完成**文字修正 + 中英双语排版**。修正错字/符号/单位，处理短标签换长标签或中英双语的换行/字号/位置，保留非目标图形。
- 输入：`/input/case.json`（原图 + labels[] + target_language + output_contract）、`task.md`。
- 输出：`/app/output/figure.svg`（修正文字后的图，矢量可编辑）+ result.json（labels/target_lang/change_note/compliance_checks）。
- 工作区：`/app/work`；脚本用 `find /skills /app -name label_fix.py` / `audit_label_fix.py` 动态定位（命中 scripts/ 下才采用，避免串包）。
- 预算 64 请求/900 秒；仅标准库（无 PIL/numpy/matplotlib 依赖）。

## 六步流程

### Step 0 — 读契约落骨架（必做）
读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架（status=partial）。

### Step 1 — 精确替换文字并排版（1 次脚本，必做）
```bash
python3 <skills>/scripts/label_fix.py --case /input/case.json --out /app/output
```
脚本把每个标签的 <text> 精确写入 correct_text，按 target_language 渲染单语或中英双语，长标签自适应字号/换行、标签竖排间隔避免重叠，生成 figure.svg + `_label_records.json`。打印的 labels/language 摘要照抄进 result.json。

### Step 2 — 核对标签摘要（1 次响应，必做）
检查脚本打印的 labels/语言版本与输入一致：标签数量守恒、文字精确、语言版本符合。

### Step 3 — 图稿自检（1 次脚本，必做）
```bash
python3 <skills>/scripts/audit_label_fix.py --case /input/case.json --out /app/output \
  --records /app/output/_label_records.json --aux /app/work/audit.json
```
取证：文字精确（渲染文本含 correct_text）、语言版本匹配、排版无重叠（行间距校验）、纯矢量无位图。FAIL 按 problems 修复→重跑。

### Step 4 — 写 result.json 全字段（必做）
填齐 output_contract 全字段：case_id、status、delivered_figure、labels（对齐 _label_records.json）、target_lang、change_note、compliance_checks（Step 3 结果）、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 关键键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "delivered_figure":"/app/output/figure.svg",
    "target_lang":"en|zh|bilingual",
    "labels":[{"label_id":"L1","text":"Phosphorylation","lang":"en"}],
    "change_note":"修正拼写；短标签换长标签并调整字号",
    "compliance_checks":{"label_text":"enforced","language":"enforced","audit":"PASS","no_bitmap":"PASS","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 异常处置
| 场景 | 处置 |
|---|---|
| 中英对照表缺失 | 以输入给的准确文本为准，缺失项记 exceptions，不擅自翻译 |
| 字体要求缺失 | 用通用字体栈，记 exceptions |
| 原图为位图无法解析 | 以输入的 labels 清单重建文字层，图形内容不臆造 |
| 预算不足 | 已修正标签保留，未处理标 unchecked，status=partial |

## 已知限制
- 仅处理中英双语及输入给定的准确文本，不自行决定术语翻译。
- 不删除科学限定语、不擅自改语言版本。
- figure.svg 是「文字层确定性重绘」，原图仅作为内容来源，不在输出中嵌入位图。
- examples/ 为合成示意（虚构），非正式答案。
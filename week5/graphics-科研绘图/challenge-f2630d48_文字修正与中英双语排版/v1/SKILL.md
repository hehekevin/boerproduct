---
name: label-fix-bilingual-layout
description: Fix text labels and redo bilingual layout in a scientific figure. Reads the case's label corrections (target labels, exact replacement text, or confirmed CN-EN mapping) and the required output language version, corrects typos/symbols/units, and lays out short-to-long or bilingual labels without overlap or occlusion. Keeps non-target graphics and relations unchanged. Emits the updated figure image, a label verification result, and a result.json satisfying the output_contract. Use when the task asks to correct figure text labels and produce the required language version while preserving the underlying graphics.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，status=partial）。
2. **文字以输入为准**：替换文字、术语中英对照、目标语言版本**全部由输入给定**，不擅自翻译术语、不擅自改语言版本。
3. **不删科学限定语**：不得为缩短文字而删掉科学限定语；不得因提示词用中文就擅自把要求英文的图改成中文。
4. **非目标内容不变**：除目标文字标签外，图形结构、颜色、指示关系保持原样。
5. **排版清楚**：换行、字号、位置、间距合理，无文字重叠、拥挤或遮挡关键图形。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定一张科研图 + 目标标签位置 + 准确替换文字/中英对照表 + 字体要求，完成**文字修正 + 中英双语排版**。修正错字/符号/单位，处理短标签换长标签或中英双语的换行/字号/位置，保留非目标图形。
- 输入：`/input/case.json`（原图 + labels[] + target_language + output_contract）、`task.md`。
- 工作区：`/app/work`；产物：`/app/output/`（更新文字后的图 + 标签核对结果 + result.json）。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name label_check.py` 动态定位。

## 六步流程

### Step 0 — 读契约抄标签工单落骨架（1 次脚本，必做）
```bash
python3 <skills>/scripts/label_check.py build --case /input/case.json --out /app/work/labels.json
```
- 抄 case_id + output_contract 全键，手写 result.json 骨架。
- labels.json = 目标标签 + 准确替换文字/中英对照 + 目标语言版本。

### Step 1 — 梳理标签工单（1 次响应，必做）
逐条确认：哪个标签要改、准确文本是什么（中英对照）、目标语言版本、字体要求。

### Step 2 — 修正文字并排版（1-2 次响应，必做）
调用生图模型：修正错字/符号/单位，按目标语言版本替换文字，短标签换长标签或中英双语时调整换行/字号/位置避免遮挡。产出图片写 `/app/output/figure.png`。

### Step 3 — 标签核对（1 次响应，必做）
把每个标签的交付文字写 result.labels[]（label_id + text + lang），记录语言版本。

### Step 4 — 机械校验（1 次脚本，必做）
```bash
python3 <skills>/scripts/label_check.py check --labels /app/work/labels.json \
  --result /app/output/result.json --out /app/work/label_check.json
```
校验：替换文字准确、语言版本符合。FAIL 按 problems 修复→重跑。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐 output_contract 全字段：case_id、status、delivered_figure、labels、target_lang、change_note、compliance_checks（Step 4 结果）、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 顶层契约字段 + 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "delivered_figure":"/app/output/figure.png",
    "target_lang":"en|zh|bilingual",
    "labels":[{"label_id":"L1","text":"准确替换文字","lang":"en"}],
    "change_note":"修正拼写；短标签换长标签并调整字号",
    "compliance_checks":{"label_text":"enforced","language":"enforced","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 校验器会抓的错（label_check.py check）
1. 标签文字与给定准确文本不符；2. 语言版本不符；3. 交付缺少标签核对结果。

## 异常处置
| 场景 | 处置 |
|---|---|
| 中英对照表缺失 | 以输入给的准确文本为准，缺失项记 exceptions，不擅自翻译 |
| 字体要求缺失 | 用通用字体栈，记 exceptions |
| 生图失败 | 保留中间结果，标 partial，exceptions 记失败点 |
| 预算不足 | 已修正标签保留，未处理标 unchecked，status=partial |

## 已知限制
- 仅处理中英双语及输入给定的准确文本，不自行决定术语翻译。
- 不删除科学限定语、不擅自改语言版本。
- examples/ 为合成示意（虚构），非正式答案。

---
name: pdf-paper-parse
description: Parse scholarly paper PDFs into a structured, evidence-backed result.json — page-anchored full-text extraction with ToUnicode CMap decoding for ligatures/Greek/scripts, two-column reading-order reordering, header/footer stripping, section/heading tree, figure/table caption classification, reference list splitting, formula-line preservation, and rectangle-grid table reconstruction. Every block carries page and (x,y) location; unreadable content is honestly marked no_text_layer instead of guessed. Use when parsing, structuring, or answering questions from an academic PDF (typically /input/case.json plus a PDF). Pure standard library, deterministic steps cost zero model requests.
---

# PDF 文献解析（pdf-paper-parse）

## 强制执行协议（最高优先级）
1. **第 0 步先落骨架**：读 `/input/case.json` 后先跑 `build_skeleton.py`，写含 case_id + output_contract 全字段的 result.json；此后 result.json 必须存在且可解析。
2. **确定性解析交脚本，模型只做判断**：文字层提取、ToUnicode 字体映射、双栏重排、页眉页脚剥离、章节/图注/参考文献切分、表格网格全部由纯标准库脚本完成（0 模型请求）；模型只负责核对结果、抽取存疑项、补写语义字段。
3. **读不出的如实标注**：无文字层的扫描页标 `no_text_layer`，不 OCR、不编造；不可解码字符计数进 uncertainty，不靠猜补齐。
4. **证据回证硬约束**：每个正文块/图/表带 page 与 (x,y) 区块；页码来自逐页提取，非自造。
5. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 validator_verdict。
6. **预算保护**：模型请求靠近 44 次或 700 秒即停止，落盘已完成的诚实部分结果。

## 五步流程

### Step 0 — 落骨架（必做）
```bash
python3 <skills>/scripts/build_skeleton.py --case /input/case.json \
  --input-root /input --out /app/output/result.json --work-dir /app/work
```

### Step 1 — 文本层提取（必做，含页坐标 + ToUnicode）
```bash
python3 <skills>/scripts/pdf_extract.py --input-root /input --out-dir /app/work/pages
```
产出每页 `{stem}.json`（文本线 x/y/text）+ `{stem}.txt`；`pdf_pages.json` 汇总。Charmap 命中数写进摘要，供保真判断。

### Step 2 — 结构解析（必做）
```bash
python3 <skills>/scripts/pdf_structure.py --pages-dir /app/work/pages --out-dir /app/output
```
产出 `pdf_structure.json`（章节/图注/表注/参考文献/双栏/页眉页脚/公式线/不可解码计数）+ `parsed_text.txt`。

### Step 3 — 表格网格解析（可选，检测到表格线时跑）
```bash
python3 <skills>/scripts/table_parse.py --pdf <pdf> --pages-dir /app/work/pages --out-dir /app/output
```
产出 `tables.json`（矩形网格骨架：行列数、x/y 线坐标）+ `tables.md`。

### Step 4 — 自检与交付（必做）
```bash
python3 <skills>/scripts/verify_check.py --result /app/output/result.json \
  --case /input/case.json --pages-dir /app/work/pages --out-dir /app/output --emit-into
```
按 verify_check 结果把结构报告回填进 result.json 的契约字段，判据看 validator_verdict。
可选增益证据：
```bash
python3 <skills>/scripts/gain_probe.py --structure /app/output/pdf_structure.json --emit-into
```

## 输出 schema（result.json）
```json
{
  "case_id":"…","status":"partial|success|failed_with_cause",
  "result":{
    "sections":[{"level":1,"title":"Introduction","page":1}],
    "paragraphs":[{"text":"…","page":1,"line":0}],
    "figures":[{"id":"Figure 1","caption":"…","page":2}],
    "tables":[{"id":"Table 1","caption":"…","page":3,"grid":{}}],
    "formulas":[{"page":4,"text":"…"}],
    "references":[{"ref_id":"1","text":"…"}]
  },
  "evidence":{"pages":[],"coverage":{}},
  "uncertainty":[{"field":"…","page":0,"reason":"…"}],
  "changes":[{"step":"…","note":"…"}]
}
```

## 四问对应
1. **提得全**：正文/图注/表注/脚注/参考文献逐字提取；页眉页脚/页码/版权行识别剔除并计数（`header_footer_removed`）。
2. **排得对**：双栏（x 聚类分栏）按左栏→右栏重排，`two_column_pages` 计数；跨页段落在 parsing-rules.md 定义。
3. **拆得清**：多级编号标题、图/表题注分类、参考文献起点、公式线（运算符/希腊字母）原样保留、矩形网格表格。
4. **核得回**：每块带 page + (x,y)；不可解码字符计数进 uncertainty；no_text_layer 如实标注。

## 异常处置
| 场景 | 处置 |
|---|---|
| 加密 PDF | status=failed_with_cause，报告原文报错 |
| 无文字层扫描件 | 标注 no_text_layer，不 OCR、不编造；uncertainty 登记 |
| 图片型表格/乱码字体 | 不可解码字符计数，tables.json note 说明 |
| output_contract 缺失 | 用默认结构，status=partial，uncertainty 说明 |
| 预算紧张 | 优先保证 result.json 键完整（值可为 unknown） |

## 增益对照与诚实边界
`gain_probe.py` 对结构报告跑两遍（正常模式六项机检全开 vs 退化模式关闭机检），污染反例注入丢章节/空页/丢图注三类错误，正常模式抓到、退化漏检。**边界**：校验层两模式对照，**不等于**平台「基础 Agent vs 参赛 Skill」白板对照。

## 资源
- `resources/parsing-rules.md`：跨页合并、题注配对、双栏顺序、页眉剥离细则
- `resources/result-template.json`：result.json 骨架模板
- scripts：build_skeleton / pdf_extract / pdf_structure / table_parse / verify_check / gain_probe（纯标准库，退出码恒 0）

## 已知限制
- 只解析文本层 PDF（FlateDecode/LZW/ASCII85）；扫描图需 OCR，本包不引入，如实标注。
- 表格为矩形网格骨架（行/列线与单元格归属），跨页续表与合并单元格最佳努力，不虚构。
- examples/ 为合成示意，非正式案例结果。
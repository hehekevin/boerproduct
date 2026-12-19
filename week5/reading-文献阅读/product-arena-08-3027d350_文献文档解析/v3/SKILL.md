---
name: pdf-paper-parse
description: Parse scholarly paper PDFs into a structured, evidence-backed result.json — page-anchored full-text extraction with ToUnicode CMap decoding for ligatures/Greek/scripts, two-column reading-order reordering, cross-page running header/footer stripping, section/heading tree, figure/table caption classification, reference list splitting, formula-line preservation, and table reconstruction from BOTH rectangle (`re`) and path-segment (`m`/`l`/`h`) vector rules with cell text assignment by (x,y). Every block carries page and coordinates, every claim is re-verified verbatim against the source page lines, unreadable content is honestly marked no_text_layer instead of guessed, and an ablation-capable 14-check validator reports validator_verdict/self_check/gates/unbacked_numbers. Use when parsing, structuring, or answering questions from an academic PDF (typically /input/case.json plus a PDF). Pure standard library, deterministic steps cost zero model requests.
---

# PDF 文献解析（pdf-paper-parse v3）

## 强制执行协议（最高优先级）
1. **第 0 步先落骨架**：读 `/input/case.json` 后先跑 `build_skeleton.py`，写含 case_id + output_contract 全字段的 result.json；此后 result.json 必须存在且可解析。
2. **确定性解析交脚本，模型只做判断**：文字层提取、ToUnicode 字体映射、双栏重排、跨页页眉页脚剥离、章节/图注/参考文献切分、表格线网格（`re` 矩形 **和** `m/l/h` 路径线段两路）与单元格文本归属，全部由纯标准库脚本完成（0 模型请求）；模型只负责核对结果、抽取存疑项、补写语义字段。
3. **读不出的如实标注**：无文字层的扫描页标 `no_text_layer`，不 OCR、不编造；不可解码字符计数进 uncertainty，不靠猜补齐。
4. **证据回证硬约束**：每个正文块/图/表/公式带 page（1 起）与 (x,y) 位置；页码来自逐页 `/Type/Page` 顺序，非自造；result 里的任何文本都必须能在该页源文本线里逐字找回（verify_check C10 抽样复算，找不回记入 `unbacked_numbers`）。
5. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 `validator_verdict`。
6. **预算保护**：模型请求靠近 44 次或 700 秒即停止，落盘已完成的诚实部分结果。

## 五步流程

### Step 0 — 落骨架（必做）
```bash
python3 <skills>/scripts/build_skeleton.py --case /input/case.json \
  --input-root /input --out /app/output/result.json --work-dir /app/work
```
output_contract 兼容 dict / 字段名 list / `fields|required_fields`；契约缺失回退默认六键并在 `changes` 记录。产出 `work/ledger.json`（契约字段台账、pdf_path）与 `work/skill_marker.json`。

### Step 1 — 文本层提取（必做，含页坐标 + ToUnicode）
```bash
python3 <skills>/scripts/pdf_extract.py --input-root /input --out-dir /app/work/pages
```
产出每页 `{stem}.json`（文本线 x/y/text）+ `{stem}.txt`；`pdf_pages.json` 汇总。Charmap 命中数写进摘要，供保真判断。

### Step 2 — 结构解析与回填（必做）
```bash
python3 <skills>/scripts/pdf_structure.py --pages-dir /app/work/pages --out-dir /app/output \
  --case /input/case.json
```
产出 `pdf_structure.json`（章节/图注/表注/参考文献/双栏/页眉页脚/公式线/保真计数）+ `parsed_text.txt`，并回填 `result.json`：
- 六个规范字段 `sections/paragraphs/figures/tables/formulas/references` 按语义写入；
- 契约里若不是规范名，按词根别名映射（section/outline→sections，figure→figures，table/grid→tables，formula/equation→formulas，refer/bibliograph→references，paragraph/body→paragraphs，`*text*`→按页拼接全文）；仍无法映射的填 `"unknown"` 并登记 uncertainty（不编造）；
- 页眉页脚：纯页码/版权行正则 **+ 跨页重复且位于页首/页尾带（y>730 或 y<70）的行**，剔除计数写 `header_footer_removed`；
- 全文档 0 字符 → `status=failed_with_cause` + `uncertainty.field=no_text_layer`，不输出正文。

### Step 3 — 表格网格解析（检测到矢量线时跑；支持 re 与 m/l）
```bash
python3 <skills>/scripts/table_parse.py --pdf <pdf> --pages-dir /app/work/pages \
  --out-dir /app/output --result /app/output/result.json
```
- 逐页取 `/Contents`，把 `m`/`l`/`h` 路径段与 `re` 四边统一还原为线段；共线聚类 + 区间合并得横线 y、竖线 x；竖线按 y 区间重叠连通成网格组；横线需覆盖表宽 ≥60%。
- 无竖线的三线表/流式排版不会被臆造成表（`note` 说明原因）；单框/页框不计为表。
- 文本线按 `bisect` 落入单元格（行自上而下、列自左而右），输出 `tables.json`（`table_id/caption/page/rows/cols/x_lines/y_lines/cells/markdown` + 每页 `h_lines/v_lines/n_tables` 统计）与 `tables.md`；`--result` 把网格按页并入 `result.result.tables[].grid`。

### Step 4 — 机械复核（必做）
```bash
python3 <skills>/scripts/verify_check.py --result /app/output/result.json \
  --case /input/case.json --pages-dir /app/work/pages --out-dir /app/output --emit-into
```
14 项检查（C1–C14，逐项独立复算，清单见下）。`--emit-into` 把 `validator_verdict`、`self_check`（item/applied/match/template_value）、`gates`、`unbacked_numbers`、`changelog` 写到 result.json 顶层；并写 `verify_check.json`。判据看 `validator_verdict`，FAIL 项逐条写在 `problems`。

### Step 5 — 增益证据（可选，交付前跑一次）
```bash
python3 <skills>/scripts/gain_probe.py --result /app/output/result.json \
  --out-dir /app/output --pages-dir /app/work/pages --case /input/case.json \
  --work-dir /app/work --emit-into
```
正常模式（14 项）vs 退化模式（`ablate=all`，只留 C1/C2/C13）双跑；再注入 5–7 类污染反例（丢章节 / pages=0 / 编造题注 / 页锚越界 / 表格单元格造假 / 有网格线却 0 表 / 不可解码未登记），要求正常抓到、退化漏检。结果写 `result.gain_evidence`。

## 校验器 14 项（verify_check.py）
| 编号 | 名称 | 复算依据 |
|---|---|---|
| C1 | contract_fields | output_contract 每个键在 result 内存在且非 null |
| C2 | case_id | 非空且与输入 case 一致 |
| C3 | pages_extracted | 结构 pages == 页文本线页数 == evidence.pages（1..N） |
| C4 | headings_anchored | 章节非空、页码合法、原文逐字可回证、与 result.sections 数量一致（无文字层时跳过） |
| C5 | captions_verbatim | 图/表题注页码合法 + 原文可回证；result.figures/tables 条目须带合法 page 与非空 id/caption |
| C6 | two_column_flag | 按源页 x 分布独立复算双栏页数，与 two_column_pages 一致 |
| C7 | formula_lines | 带页码、含数学符号、原文可回证、与 result.formulas 数量一致 |
| C8 | header_footer_removed | 独立复算「纯页码行 + 跨页重复页首/页尾行」数 ≤ 已剔除数；paragraphs 不残留纯页码行 |
| C9 | table_grid_consistent | rows/cols 与线数一致、cells 维度正确、单元格文本在该页源文本线可回证、题注进结构、检出网格线的页不得 0 表、result.tables 已并入网格、tables.md 同步 |
| C10 | evidence_backed | 抽样正文段/标题/题注/公式/参考文献逐字回证，不回证进 unbacked_numbers |
| C11 | undecodable_honest | fidelity 计数存在、源里确有不可解码字符时不得为 0、>0 必须在 uncertainty 登记 |
| C12 | no_text_layer_honest | 空/无文字层必须 status=partial\|failed_with_cause + uncertainty 标 no_text_layer 且不输出 paragraphs |
| C13 | verdict_status_enum | status 枚举合法；校验 FAIL 时 status 不得为 success；内嵌 verdict 与复算一致 |
| C14 | top_level_shape | result/evidence/uncertainty/changes 类型正确 |

`--ablate all` 关闭 C3–C12、C14（只留 C1/C2/C13），供 gain_probe 退化模式对照。

## 输出 schema（result.json）
```json
{
  "case_id":"…","status":"success|partial|failed_with_cause","status_reason":"…",
  "result":{
    "sections":[{"level":1,"title":"1. Introduction","page":1}],
    "paragraphs":[{"text":"…","page":1}],
    "figures":[{"id":"Figure 1. …","caption":"…","page":1}],
    "tables":[{"id":"Table 1. …","caption":"…","page":1,
               "grid":{"rows":4,"cols":3,"x_lines":[],"y_lines":[],"cells":[["Sample","Coating","sigma (mS/cm)"]],"table_id":"Table 1"}}],
    "formulas":[{"page":1,"text":"sigma = sigma0 exp(-Ea / kT)   (1)"}],
    "references":[{"ref_id":"1","text":"…"}]
  },
  "evidence":{"pdf_path":"…","pages":[1,2],"coverage":{}},
  "uncertainty":[{"field":"…","page":0,"reason":"…"}],
  "changes":[{"step":"…","note":"…"}],
  "validator_verdict":"PASS","self_check":[],"gates":{},"unbacked_numbers":[],
  "changelog":[]
}
```

## 四问对应
1. **提得全**：正文/图注/表注/参考文献逐字提取；纯页码与跨页重复页眉页脚剔除并计数（`header_footer_removed`，C8 复算）。
2. **排得对**：双栏（x 聚类分栏）按左栏→右栏重排，`two_column_pages` 计数（C6 复算）。
3. **拆得清**：多级编号标题、图/表题注分类、参考文献起点、公式线原样保留、矢量线网格表格（`re` + `m/l`）+ 单元格文本（C4/C5/C7/C9）。
4. **核得回**：每块带 page + (x,y)；不可解码字符计数进 uncertainty；no_text_layer 如实标注；抽样逐字回证（C10/C11/C12）。

## 异常处置
| 场景 | 处置 |
|---|---|
| 加密 PDF | status=failed_with_cause，报告原文报错 |
| 无文字层扫描件 | 标注 no_text_layer，不 OCR、不编造；uncertainty 登记（C12 核对） |
| 图片型表格/乱码字体 | 不可解码字符计数，tables.json note 说明 |
| 契约键名非规范名 | 词根别名映射；映射不了填 unknown + uncertainty（C1 只要求非 null） |
| 表格无竖线（三线表） | 不臆造网格，note 说明原因 |
| 预算紧张 | 优先保证 result.json 键完整（值可为 unknown） |

## 增益对照与诚实边界
`gain_probe.py` 对同一份产物跑两遍（正常 14 项 vs 退化 3 项），并注入 5–7 类污染反例，正常模式抓到、退化漏检。**边界**：这是校验层两模式对照，**不等于**平台「基础 Agent vs 参赛 Skill」白板对照；平台对照由平台生成。

## 资源
- `resources/parsing-rules.md`：页眉页脚带、双栏顺序、跨页合并、题注配对、表格网格规则
- `resources/result-template.json`：result.json 骨架模板
- `examples/`：合成示例的输入 case 与示例 result（PDF 为二进制，按包规范不随包分发）
- scripts：build_skeleton / pdf_extract / pdf_structure / table_parse / verify_check / gain_probe（纯标准库，退出码恒 0）

## 已知限制
- 只解析文本层 PDF（FlateDecode/LZW/ASCII85）；扫描图需 OCR，本包不引入，如实标注。
- 表格只重建有矢量网格线的表（`re` 矩形或 `m/l` 线段）；无竖线三线表、合并单元格、跨页续表为最佳努力，不虚构。
- 公式为行级保真（原文保留 + 页码），不做 LaTeX/符号结构还原。
- examples/ 为合成示意，非正式案例结果。

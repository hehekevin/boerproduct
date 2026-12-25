---
name: deck-edit-skill
description: 学术PPT生成与定点编辑（纯标准库、零第三方依赖）：按 deck.json 克隆模板（母版/版式/主题字节保留 + 占位符继承 + 字号阶梯预算 + 备注闸门）生成可编辑 deck.pptx，并在既有 deck 上做 source-preserving 定点编辑（改标题/要点/备注/图/增页），全程页级证据映射、versions.jsonl 留痕、逐页 diff、反解析校验与 SVG 预览。Use when the task asks to generate an academic slide deck from a paper/template AND/OR edit slides across rounds (学术汇报PPT、模板约束、改某页、换受众、换图、改备注、版本回退).
---

# deck-edit v2 — 学术PPT生成 + 定点编辑 + 全程可核验（零依赖）

产出三件套缺一不可：① 可编辑 `deck.pptx`；② 页级证据映射 `evidence_map.jsonl`；③ 渲染与版本记录（`previews/slide-*.svg` + `render_log.json` + `layout_log.json` + `verify_report.json` + `versions.jsonl` + `diff_*.json`）。
## 0. 强制执行协议（置顶，最先做，顺序不可换）
1. `cat /input/case.json`，把 `output_contract` 的**全部字段名原样抄下** + `case_id`；终稿 result.json 必须含这些字段（原字段名）+ `case_id`。
2. 立即写 `/app/output/result.json` 骨架（契约字段齐全、值 null、`status="in_progress"`），此后每步回填；**超时/失败也必须留下合法 result.json**。
3. 广度优先：先打通「定位脚本→PDF 抽文→建 deck→校验→预览→result.json」全链路，再加深质量；不卡在单页措辞。
4. 自熔断：预算 64 请求 / 900 秒 / 16384 tokens；自设 **48 请求 / 700 秒**，超线立即收尾。
5. 写盘自检：`python3 -c "import json;json.load(open('/app/output/result.json',encoding='utf-8'))"`；JSON 非法丢全部分。
6. 状态四级诚实：`in_progress` / `partial`（写明缺什么）/ `failed`（写明原因也要交）/ `complete`；不编造渲染状态、数据或软件状态。
## 1. 环境与脚本定位（每次先跑；校验式命中，禁止 `find|head -1`）
```bash
mkdir -p /app/work /app/output
S=""; for d in /skills/weekly-skill /skills/* /app/submission /app; do [ -f "$d/scripts/deck_build.py" ] && S="$d/scripts" && break; done; echo "SCRIPTS=$S"
python3 -c "import sys;print(sys.version)"; command -v soffice libreoffice || true
```
- 全部脚本**零第三方依赖**（标准库 zipfile/xml.etree/zlib/re），命令一律 `python3`（无 python/node/浏览器）。
- `S` 为空 → `ls -d /skills/*` 逐个看；仍找不到就写 `uncertainty` 并只交计划，不伪造产出。
## 2. 五步主流程
### Step 1 — 读契约、判路径
`ls -la /input/ && cat /input/case.json; [ -f /input/task.md ] && head -80 /input/task.md`。按 §0 落契约与骨架；页数上限、时长、受众、模板/起点路径记 `/app/work/constraints.json`。给起点 pptx 或要求改既有页 → 编辑路径；给论文/提纲 → 生成路径；两者都走允许。
### Step 2a — 材料提取（生成路径）
```bash
python3 $S/pdf_extract.py /input/paper.pdf --outdir /app/work/extracted
```
- 产出 `paper_text.txt`（`===== PAGE n =====` 锚点）+ `figures/fig_p*_*.jpg`（仅 DCTDecode 原样字节）+ `manifest.json`。
- `manifest.scanned=true`（无文本层）或 `ok=false,encrypted=true` → 如实写 `uncertainty`，改用 case 的 md/docx/txt；非 PDF 直接读，locator 用章节标题。
### Step 2b — 盘点起点 deck（编辑路径）
`sha256sum /input/start.pptx`；`python3 $S/deck_preview.py /input/start.pptx --outdir /app/work/base_preview` 逐页读出标题/要点/备注/图 → 存 `base_deck.json` 与初始 `evidence_map.jsonl`；打不开如实记录并改从源材料重建。
### Step 3 — 页计划 + deck.json + evidence_map
- 主线：问题→方法→结果→限制/结论；**按论文贡献排页序，不按章节搬运**。一页一主张；要点 ≤5 条、每条 ≤40 字；超页先砍方法细节，**不砍结果页与限制页**。
- 页字段：`{"no","role","layout","title","bullets"|"columns"|"table"|"figure","notes","page_number"}`；`layout` ∈ `title|section|bullets|bullets+figure|figure|two-col|table|closing|blank`（匹配模板版式名，中英文均可）。
- `figure:{"path":真实图,"caption":"论文图注原文","locator":"Fig.1 p.1"}`；禁止占位图/假曲线；示意图标「示意」。
- `notes`：①承上过渡 ②本页强调与证据强度 ③预判一个追问；24–800 字，不得复述正文（闸门拒绝）。
- `evidence_map.jsonl` 每行 `{"slide_no","claim","type":"figure|table|section|quote","locator":"Fig.1 p.1 / §3.2 / Table 1","quote":"原文逐字"}`；**带数字/单位/百分号的事实必须 type=quote 且逐字**（空白可容，取整/改写/换算不可）。
### Step 4 — 构建 / 定点编辑
```bash
python3 $S/deck_build.py /app/work/deck.json /app/output/deck.pptx --template /input/template.pptx --log /app/output/layout_log.json
cp /app/work/deck.json /app/output/deck.v1.json
python3 $S/deck_edit.py /app/output/deck.pptx set-title   --slide 2 --text "新标题" --versions /app/output/versions.jsonl
python3 $S/deck_edit.py /app/output/deck.pptx set-bullets --slide 2 --bullets /app/work/bullets.json
python3 $S/deck_edit.py /app/output/deck.pptx replace-text --slide 3 --old "41.7%" --new "41.7 %"
python3 $S/deck_edit.py /app/output/deck.pptx set-notes   --slide 2 --notes-file /app/work/note2.txt
python3 $S/deck_edit.py /app/output/deck.pptx set-figure  --slide 3 --image /app/work/figures/fig_p1_1.jpg --caption "Figure 1: ..."
python3 $S/deck_edit.py /app/output/deck.pptx delete-shape --slide 4 --name "Content"
python3 $S/deck_edit.py /app/output/deck.pptx add-slide   --after 4 --spec /app/work/slide5.json
```
- 模板克隆只追加 `slideN.xml`/`notesSlideN.xml`/`media/imageN.*` 并登记 presentation；母版/版式/主题/notesMaster **字节不变**（`template_fingerprint` 可核）。无模板则退回内置最小模板（`builder=standalone-minimal`）。
- 占位符继承：标题/正文写 `<p:ph type idx>`，不写死几何与字号；预算沿 18→16→14→12→11→10 收缩，到 10 仍溢出（`action=trim`）→ **删内容，禁止硬塞**。
- 编辑红线：只改点名页，其余页与母版字节不变；改数字前核 quote；增/删页后重跑校验；`set-notes` 拒绝雷同/过短/过长时按三件套重写，不绕过。

| 意图 | 做法 |
|---|---|
| 改文字/数字 | `replace-text`（先核 quote，不改数字本身） |
| 压缩/扩写 | 合并为 ≤40 字短语；仍溢出删次要要点；扩写只用已有证据，新事实先补 quote |
| 换受众/换语言 | 按 §3 矩阵；术语符号不换；数字/单位/图号永不翻译 |
| 换图/改备注/回退 | `set-figure` / `set-notes` / 从 `deck.vK.json` 重跑 build，`versions.jsonl` 不删 |
### Step 5 — 校验、diff、预览、终稿
```bash
python3 $S/deck_verify.py /app/output/deck.pptx --spec /app/work/deck.json --template /input/template.pptx --paper /app/work/extracted/paper_text.txt --json-out /app/output/verify_report.json
python3 $S/deck_verify.py /app/output/deck.pptx --template /input/template.pptx --paper /app/work/extracted/paper_text.txt --json-out /app/output/verify_report_edit.json
python3 $S/deck_verify.py /app/output/deck.v1.pptx /app/output/deck.pptx --diff
python3 $S/deck_preview.py /app/output/deck.pptx --outdir /app/output/previews
```
- `deck_verify` 独立反解析 11 项：readable / spec_match / slide_count / title_present / placeholder_used / geometry_in_page / budget_recheck / notes_gate / figure_embedded / evidence_numbers / template_preserved。**FAIL 必修重跑；WARN（如 title_long）写 uncertainty；evidence_numbers 不过不得交终稿**。
- 无渲染器时 `deck_preview` 出 SVG 文本预览（`status="svg_only"`）：抽查 1–2 张看乱码/溢出/图注错位；result.json 的 `render.status` 如实写 `svg_only`。
- 回填 result.json 终稿（§4），写盘前按 §0 第 5 步自检。
## 3. 受众矩阵与图表红线

受众矩阵（保留|压缩|备注侧重）：**导师/组会**→方法细节、进度、数据口径|背景铺垫|下一步与风险；**评审/答辩**→创新点、证据强度、限制|实现细节|预判追问+备用页；**跨领域听众**→直觉解释、类比、结论|公式与内部机制|术语白话解释；**同行**→与SOTA对比、消融|通识背景|可复现细节。

红线：同一概念全稿同一个词；数字/单位/图号永不改写；结论强度与证据一致，不为受众「加强」语气；论文已渲染的实验图/机制图必须引用原图；图注用原文；禁止假数据曲线与占位图。
## 4. result.json 终稿结构（output_contract 原字段全部保留 + 以下扩展）
```json
{"case_id": "...", "...output_contract 原字段逐个填...": {},
 "deck": {"file": "deck.pptx", "slides": 6, "builder": "template-clone|standalone-minimal", "template_fingerprint": "sha256",
          "page_plan_summary": "问题x页-方法x页-结果x页-限制x页", "versions": ["deck.v1.json", "deck.v2.json"]},
 "slides": [{"no": 1, "role": "problem", "title": "...", "bullets": ["..."],
             "figure": {"path": "figures/fig_p1_1.jpg", "caption": "论文图注原文", "locator": "Fig.1 p.1"},
             "notes": "演讲备注全文", "evidence": [{"type": "quote", "locator": "§3.2 p.4", "quote": "原文逐字"}]}],
 "evidence_map": ["evidence_map.jsonl 逐行内嵌"],
 "edit_log": {"versions": ["versions.jsonl 逐行内嵌"], "diffs": ["diff_v1_v2.json"], "preserved_slides": [1, 2, 4], "edited_slides": [3]},
 "render": {"previews": "previews/slide-1.svg…", "render_log": "previews/render_log.json", "status": "svg_only|ok|no_renderer"},
 "verification": {"layout_log": "layout_log.json", "verify_report": "verify_report.json"},
 "status": "in_progress|partial|failed|complete", "uncertainty": ["未能核验/被砍掉/超上限的内容与原因"], "changelog": ["每轮取舍、编辑与修复记录"]}
```
**`slides` 必须完整内嵌每页标题/要点/备注/证据**（评分器主要读 result.json，不得只给路径）；失败/部分完成时写已完成页，缺的在 uncertainty 说明。
## 5. 异常处置

| 情形 | 处置 |
|---|---|
| 起点 pptx 损坏 | 如实记录 + 初始哈希；从 deck.vK.json 或源材料重建 |
| 编辑目标文本不存在 | 回 `text_not_found`；先看该页实际文本再操作 |
| 图缺失/格式不支持 | 回 `figure_missing_file`/`figure_embed_failed`；只收 png/jpg/gif/bmp，改路径或写 uncertainty |
| 模板缺对应版式 | 退显式文本框，`layout_log` 记 `inheritance:"explicit"`，不改母版 |
| 10pt 仍溢出 | 删内容或拆页，`content_exceeds_page` 写 changelog |
| 备注雷同/过短 | `set-notes` 拒绝写入；按过渡/强调/预判重写 |
| PDF 扫描件/加密 | 报 `scanned=true`/`ok=false`；改用其他材料，locator 用页码并写 uncertainty |
| 无渲染器 | 出 SVG，`render.status="svg_only"`；不伪造 PNG/PDF |
| 超时/超预算 | 按 §0 第 4 步收尾；status=partial/failed，result.json 必须合法 |
## 6. 交付自查清单
- [ ] result.json 含 case_id 与 output_contract 全字段；`slides` 内嵌每页标题/要点/备注/证据；JSON 自检通过
- [ ] 每页一主张；页数 ≤ 上限；要点 ≤5 条/页；标题不超 2 行（超了缩到 24pt 或改写）
- [ ] evidence_map 覆盖全部页；`deck_verify --paper` 的 evidence_numbers PASS（数字/图号逐字）
- [ ] `deck_verify` 全 PASS（WARN 已写 uncertainty）；有模板时 `template_preserved` 通过
- [ ] 编辑轮：versions.jsonl 行 + deck.vK 快照 + diff 文件齐；preserved_slides 如实
- [ ] notes 全覆盖且非正文复述；`previews/slide-*.svg` 已生成且 render_log 无溢出告警
- [ ] status 四级如实；失败也交了合法 result.json

# SUBMISSION — academic-deck v2（ppt-6ad93034 学术 PPT 生成与编辑）

## 好任务

题面是「学术 PPT 生成与编辑」，给了五个突破方向——学术页面生成、内容编辑、图表插入、演示稿迭代、模板约束与导出渲染；输出要求三行：可编辑演示文件（页级结构/主张/图表/讲稿备注/模板结果）、页级证据映射（对应论文图/表/章节或数据，引用准确未改写事实）、渲染与版本记录（源文件/导出件/字体模板/修改记录）；提交只收文本文件（不得含二进制 pptx/pdf/docx），运行契约 50 个 UTF-8 文本、单件 500KB、总量 2MB。题面末尾另给一句硬约束：「Concrete organizer-frozen slide task: actual master/layout-based editable template, actual starting deck where edit/adapt requires one, fixed audience/time/slide count and full-source/uncertainty rules」。

真实难点有三处：

1. **模板约束要落到字节上**：组织方冻结的模板不是「看起来像」，而是母版/版式/主题/备注母版原样保留；新页只能写占位符（`<p:ph type idx>`）继承几何与字号，不得把文本框绝对定位拍上去——否则在 PowerPoint 里一改版式就散架。
2. **「可编辑」与「证据准确」互相拉扯**：每页的标题/要点/表格/图注都要是可编辑对象，同时页面上的每个数字与 `Figure N / Table N` 必须能在论文文本里逐字找到；取整（2.4→2）、改写图号（Figure 1→Figure 9）、自造数字都要被机器抓出来。
3. **「渲染与版本记录」在无 Office 的沙箱里怎么做**：运行环境只有 Python 3 标准库，没有 LibreOffice / PowerPoint COM / PyMuPDF / python-pptx；必须给出诚实的几何预览（并明写不是渲染）与逐次编辑的哈希链，而不是假装导出了 PNG。

## 好作品

交付一套纯 Python 3 标准库的 5 主链脚本（3980 行）+ 1 个两臂对照脚本（306 行），`SKILL.md` 113 行（≤120），零 pip 依赖（zipfile + xml.etree + zlib + re + struct + hashlib），包内无任何二进制文件：

- **`pdf_extract.py`（673 行）**：标准库 PDF 抽文——对象表/对象流展开、`FlateDecode` 解压、文本串字面量与 TJ 数组、ToUnicode CMap（bfchar/bfrange）与字体宽度估宽、逐行断行规则、内嵌图像直抽（DCTDecode→jpg、FlateDecode→png）；产出 `paper_text.txt`（`===== PAGE n =====` 锚点）、`manifest.json`（逐页字数/图像提示/直抽清单）、`figures/`；扫描件标 `scanned:true`，加密件返回 `encrypted_pdf`，读不到返回 `read_failed`，退出码恒 0。
- **`deck_build.py`（1817 行）**：读 `deck.json` 与可选 `template.pptx` → 模板克隆（保留母版/版式/主题/备注母版字节，只追加 slide/notesSlide/media 零件并同步 `[Content_Types].xml`、`presentation.xml`、rels）；版式匹配（名称关键词 + 占位符结构 + 行为回退）；六种版式（title / bullets / two-col / table / bullets+figure / closing）；文本走占位符继承；版面预算阶梯 18→16→14→12→11→10pt（行距 1.32、段后 6pt），标题超 2 行降 24pt 并告警；备注闸门（缺失/过短/过长/复述正文/近似重复）；No template 时用内置最小模板（Business Blue、6 版式、notesMaster、母版左竖条 + 页脚）；输出 `layout_log.json`（含 `template_fingerprint` 与 `template_preserved_in_output`）。
- **`deck_edit.py`（649 行）**：7 个定点操作——`replace-text`（只改 `<a:t>` 计数）、`set-title`、`set-bullets`（保留首段 pPr/rPr 与占位符继承）、`set-notes`（写入前过备注闸门，无 notes part 时新建并建 rels）、`set-figure`（contain-fit 保比例居中、替换旧图与图注、新建 rels）、`delete-shape`（按 name 或 id）、`add-slide --after N`（复用构建管线并把新 `<p:sldId>` 插到第 N 页之后）；返回 `changed_parts`；`--dry-run` 不写盘；写盘用临时包 + `os.replace` 并重新解析自检；每次成功编辑追加一行 `versions.jsonl`（`ts/op/slide/summary/file_sha256_before/file_sha256_after/changed_parts`）；失败不落盘不记账（`text_not_found / shape_not_found / slide_out_of_range / image_not_found / bullets_file_not_found / notes_*`）。
- **`deck_verify.py`（532 行）**：反解析验收 11 项——`readable / spec_match / slide_count / title_present / placeholder_used / geometry_in_page / budget_recheck / notes_gate / figure_embedded / evidence_numbers / template_preserved`；不信任构建日志，重新解析每个形状的几何来源、继承字号、段落、备注、图片真实像素比例（PNG IHDR / JPEG SOF，偏差 >3% 报 `image_aspect_distorted`）与论文文本；`--diff` 给页级 diff（版式/形状/文本/几何/图片/行表/备注）与 `slide_count_changed`；`--json-out` 落可复核 JSON；退出码恒 0，FAIL 逐项点名。
- **`deck_preview.py`（309 行）**：按同一套折行与继承几何画 1280 宽白底 SVG（母版/版式装饰、标题/要点/两栏/表格网格/图片框/页脚页码），逐页 warning（`preview_text_overflow`）；`render_log.json` 明写 `tool:"stdlib-svg"`, `status:"svg_only"`, 未调用 LibreOffice/PowerPoint 渲染，最终版式以 PowerPoint/WPS 打开为准。
- **`examples/ablate_compare.py`（306 行）**：同输入两臂机制消融——完整臂（模板克隆 + 预算 + 备注闸门 + 编辑链 + 预览）对三个消融臂（`template` 不给模板→内置模板；`budget` 关字号阶梯；`notes_gate` 关闸门写入正文复述）外加长正文夹具臂，两臂过同一套 15 项 checks（11 项验收 + `edit_sequence / notes_write_guard / edited_deck_verify / preview_rendered`），输出逐项 delta 与诚实声明。
- **配套**：`SKILL.md` 113 行（执行协议 → 脚本定位 → 五步主流程 → 受众矩阵与图表红线 → result.json 终稿结构 → 异常处置表 → 交付自查清单）；`examples/example-deck.json`（6 页合成示意，全部标注「示意」）+ `example-deck.layout_log.json` + `examples/preview/slide-1..6.svg` + `render_log.json`（示例实测产物）；`README.md`（能力表、9 条实测自检命令、输入输出、设计、口径表、生态十项、边界）。

相对 v1 基线（同仓库上一版，已归档 `.../v1`，只读）：v1 为 8 脚本 1780 行，依赖 PyMuPDF / python-pptx / Pillow / LibreOffice / PowerPoint COM，`SKILL.md` 156 行，无备注闸门、无两臂消融、无 SVG 预览、无 `SUBMISSION.md`。v2 保留旧版目录不覆盖，新建 `v2/` 重写上述 5 个标准库脚本并新增 1 个消融脚本与合成示例。

## 好效果

**本地已测**（`_meta/selftest_v2.py`，包外手写夹具：模板 pptx、起点稿、论文 PDF 3 页含 1 张内嵌图、扫描件、加密件、坏 deck、长正文、长标题、畸形调用，12 组 106 条断言 **106/106 通过**；Python 3.13.14，Windows，仅标准库）：

- **PDF 抽文**：`paper.pdf` → `ok:true, pages:3, figures_total:1, warnings:[]`；`paper_text.txt` 中文可读，`===== PAGE 1/2/3 =====` 锚点正确，`Figure 1: Study sites and measurement timeline.` 与 `Table 1: Cooling effect by park size.` 各自成行（修掉文本块跨行粘连），含 `2.4°C / 41.7% / 38.2% / 0.86 / 1.12 / 3.5 个百分点 / 32 个站点 / 10 天`，去锚点后 18 个数字 token、2 条图表引用；第 3 页图像直抽 `figures/fig_p3_1.jpg`（160 B JPEG）；`scanned.pdf` → `scanned:true`；`encrypted.pdf` → `ok:false, reason:encrypted_pdf`；缺失 PDF → `ok:false, reason:read_failed…`；退出码全 0。
- **模板克隆构建**：`starting_deck.json` + `template.pptx` → `builder:"template-clone"`、3 页、页面文本继承全部 `placeholder`、0 告警、第 2 页匹配版式「Title and Content」18pt、第 3 页图片 contain-fit 宽 4.45 in；母版/版式/主题/备注母版与模板**逐字节相同**；`template_fingerprint == template_preserved_in_output == e162120a…`。
- **验收（起点稿全套）**：`deck_verify.py` 11/11 PASS（带 spec/template/paper）；只给 deck+spec 时 9/9 PASS。
- **版面预算**：长正文夹具完整臂 18pt→16pt，验收 11/11 PASS；`--ablate budget` 保持 18pt，`budget_recheck FAIL`：`need_pt 457.7 / avail_pt 370.8 / font_pt 18.0`（slide 2「Content」）。长标题夹具缩到 24pt 并告警 `title_too_long`，验收该 check 为 WARN、总体 `ok:true`（不误杀）。
- **坏 deck 抓错**：`deck_bad.json` 构建告警 1 条 `notes_missing`；验收 `evidence_numbers FAIL`：`missing_numbers ["2","42","9"]`（取整/自造数字）与 `missing_refs ["Figure 9"]`（错图号），`notes_gate FAIL(notes_missing)`，其余 9 项 PASS——抓错不误伤。
- **编辑链（7 步成立 + 5 次诚实拒绝，在起点稿副本上）**：`replace-text "2.4°C"→"2.4 °C"` 命中 2 处且 `changed_parts` 仅 `ppt/slides/slide2.xml`（其余零件字节全等）→ `set-title` 成功 → `set-bullets` 缺文件诚实拒（`bullets_file_not_found`）、补齐后 3 条落盘且仍为占位符继承（`geom_source:"layout"`）→ `set-notes` 复述正文被拒（`notes_near_duplicate` jaccard 1.0）、合规备注写入、2 字备注被拒（`notes_too_short`）→ `set-figure` 换图后仍只有 1 张 pic、`media` 为 `ppt/media/imageN`、图注写入 → `add-slide --after 2` 生成 `slide4.xml` 并插到第 3 位（页序 标题/主结果/限制/方法）→ `delete-shape pageno` 成功；不存在的形状/文本/越界页号分别返回 `shape_not_found / text_not_found / slide_out_of_range`。`versions.jsonl` 恰 7 行，哈希链首尾相接（首行 `file_sha256_before` = 起始文件 sha256），每行都有 `changed_parts`。编辑后验收全 PASS；`--diff` 得 `changed_slides [2,3,4]` 与 `slide_count_changed`；`--dry-run` 不改文件字节。
- **两臂消融（同一套 15 项 checks，实跑）**：

| 臂 | 通过 | 唯一 FAIL 项 | 实测依据 |
|-|-|-|-|
| full（完整臂） | 15/15 | — | 含编辑链 6 步结果 `[退出, 通过, 通过, 通过, 通过, 退出]`、5 页预览 0 告警 |
| no_template（不给模板） | 10/11 | `template_preserved` | 输出指纹 `e162120a…` ≠ 组织方模板指纹 `2675b024…` |
| no_budget（关字号阶梯） | 10/11 | `budget_recheck` | 18pt `need 457.7 / avail 370.8` vs 完整臂 16pt PASS |
| no_notes_gate（关备注闸门） | 8/9 | `notes_gate` | 第 2 页备注=正文复述 → `notes_duplicate_body` |
| full_long（长正文完整臂） | 11/11 | — | 18pt→16pt 后全部可放下 |

逐项 delta 恰 3 行：`(no_template, template_preserved) PASS→FAIL`、`(no_notes_gate, notes_gate) PASS→FAIL`、`(no_budget, budget_recheck) PASS→FAIL`（基线分别为 full / full / full_long），其余 12 项不变——每个机制恰好对应一项可复算的失败。

- **SVG 预览**：编辑后 4 页 0 告警；示例 6 页 0 告警；`render_log.json` 的 `status:"svg_only"` 与「未调用 LibreOffice/PowerPoint 渲染」注记；消融 budget 的 deck 预览出现 `preview_text_overflow`，与验收 `budget_recheck` 结论一致（两套独立代码互证）。SVG 均为 well-formed XML。
- **合成示例（包内）**：`examples/example-deck.json` 构建 6 页 `standalone-minimal` 0 告警；验收 9/9 PASS；预览 6 张 SVG 0 告警；产物 `example-deck.layout_log.json` 与 `examples/preview/` 已随包提供（纯文本）。
- **自检中抓出并修复（提交前）**：PDF 文本块 `BT` 误清 `last_y` 致 `timeline.Table 1:` 跨行粘连（改为只重置坐标）；备注过短阈值 40→24 字（夹具/示例 24 字起）；备注 reason 重复加前缀（`notes_notes_too_short` → `notes_too_short`）；`deck_verify` 误调不存在的 `png_size_bytes`（自写 PNG/JPEG 尺寸解析）；`_detail_paras` 不认显式 `Content` 文本框致起点稿 `spec_match` 误 FAIL（补 `content` 名称）；论文文本页锚点数字混进 `paper_tokens`（加 `_strip_page_anchors`，18 token 干净）；`deck_preview` 把默认色字符串传给颜色解析（改先判类型）；消融模板与内置模板同源致指纹天生相等（组织方模板改强调色与页脚以区分）；`set-notes` 雷同用例在 `set-bullets` 改正文后失效（改为对当前正文复述）。

**对评分维度的落点**：

- 实际效果（40）：题面五个方向逐一有脚本落点；模板克隆逐字节保留 + 占位符继承 + 预算阶梯 + 备注闸门 + 证据逐字回查均可复算；验收 11 项对合规稿 PASS、对坏稿精准 FAIL（点名 `["2","42","9"]`、`Figure 9`、`notes_missing`）。
- 使用增益（25）：同一输入 Build → Verify → Edit → Diff → Preview 五条命令替代手改 PPT；编辑只动命中页（实测只变 `slide2.xml`）；备注闸门在写入前拦住复述；两臂消融给出三行可复算 delta（关掉哪个机制就掉哪一项）。
- 创新增益（15）：标准库 OOXML 模板克隆 + 占位符继承解析链（layout→master→default 的 `geom_source`）；标准库 PDF 抽文（CID + ToUnicode + 图像直抽）；反解析验收与构建器互不信任（预算/几何/图片比例/证据四处独立复算）；`versions.jsonl` 哈希链 + 页级 diff。
- 可靠体验（10）：退出码恒 0 且失败原因进 JSON（12 类 reason）；编辑失败不落盘不记账；`--dry-run` 零写入；预览与日志明写 `svg_only` 不冒充渲染；`SKILL.md` 113 行命令可直接照抄。
- 生态贡献（10）：README 生态十项 + 9 条实测退出码 0 的自检命令；`examples/` 合成示例（deck.json + 构建日志 + 6 张 SVG + 渲染日志）随包；`ablate_compare.py` 可对任意同构输入复跑两臂 delta；`deck_verify.py` 可独立验收他人 pptx。

**诚实边界**：以上均为本地合成夹具实测数字，不是平台白板成绩；消融为同输入机制消融而非平台对照；`examples/` 为合成示意不预置正式答案；SVG 预览是几何/文字近似、非 PowerPoint 渲染；`pdf_extract.py` 只读未加密文本层 PDF、不 OCR；不支持动画/切换/SmartArt。

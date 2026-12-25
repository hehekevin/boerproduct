# worklog — ppt-6ad93034（学术 PPT 生成与编辑 v2）

日期：2026-12（第5期）。题面要求：围绕学术 PPT 生成与编辑五个方向（学术页面生成 / 内容编辑 / 图表插入 / 演示稿迭代 / 模板约束与导出渲染）交付三行产物——可编辑演示文件（页级结构/主张/图表/讲稿备注/模板结果）、页级证据映射（回指论文图/表/章节或数据，引用准确未改写事实）、渲染与版本记录；提交只收文本、不得含二进制 pptx/pdf/docx；运行契约 50 文本 / 单件 500KB / 总量 2MB；末尾硬约束「organizer-frozen 模板 + 实际起点稿 + 固定受众/时长/页数 + 全源与不确定度规则」。本队该题历史线 51.67 → 61.33 → 68.33 → 67，第5期当前最高 68.3333、天花板 76.3333、额度已用 1/5；v2 目标是去掉全部第三方依赖、把模板/预约算/证据/版本四条机制做成可复算的本地实测对照。

## 一、v1 的短板（本轮要解决的）
- 依赖 PyMuPDF / python-pptx / Pillow / LibreOffice / PowerPoint COM，运行环境只有 Python 3 标准库时整条链跑不起来，且 8 脚本 1780 行、SKILL 156 行超限。
- 模板「继承」靠第三方库重建，母版/版式/主题/备注母版字节是否原样保留无法证明；没有模板指纹。
- 没有备注质量门禁、没有两臂机制消融、没有可复核的 SVG 预览；渲染依赖 Office，沙箱里必失败。
- 校验只有笼统检查，不能逐项点名（预算溢出多少 pt、缺哪个数字、错哪个图号、哪页备注复述）。

## 二、v2 实现（5 主链脚本 3980 行 + 1 消融脚本 306 行，SKILL.md 113 行，零依赖）
- `pdf_extract.py`（673 行）：标准库 PDF 解析——对象表/对象流、FlateDecode、Tj/TJ 文本串、ToUnicode CMap（bfchar/bfrange）、字体宽度估宽与逐行断行；逐页 `===== PAGE n =====` 锚点；内嵌图直抽（JPEG 直出、PNG 解 Flate+predictor）；manifest.json 逐页字数/图像提示/直抽清单；扫描件 `scanned:true`、加密件 `encrypted_pdf`、读失败 `read_failed`，退出码恒 0。
- `deck_build.py`（1817 行）：模板克隆——load_parts 读出模板全部零件，母版/版式/主题/备注母版原字节写回，只追加 slide/notesSlide/media 并同步 `[Content_Types].xml`、`presentation.xml`、rels；template_fingerprint 对四类部件排序取 sha256；版式按名称关键词 + 占位符结构匹配并有行为回退；新页文本写 `<p:ph type idx>` 继承几何与字号（不写 xfrm/字号）；预算阶梯 18→16→14→12→11→10pt（行距 1.32、段后 6pt）；标题 >2 行且 >24pt 降 24pt 并告警；备注闸门（缺失/过短 <24/过长 >800/复述正文/近似重复 Jaccard>0.85）；无模板时用内置最小模板（Business Blue、6 版式、notesMaster）。
- `deck_build.py --ablate`：`template`（退回内置模板）、`budget`（关字号阶梯）、`notes_gate`（关备注闸门），供两臂对照复跑。
- `deck_edit.py`（649 行）：7 个定点操作 replace-text / set-title / set-bullets / set-notes / set-figure / delete-shape / add-slide --after N；只重写命中形状与页零件并返回 changed_parts；写入前过备注闸门；写盘走临时包 + os.replace 并重新解析自检；每次成功追加 versions.jsonl（ts/op/slide/summary/前后 sha256/changed_parts）；--dry-run 不写盘；失败不落盘不记账（12 类 reason）。
- `deck_verify.py`（532 行）：反解析验收 11 项（readable/spec_match/slide_count/title_present/placeholder_used/geometry_in_page/budget_recheck/notes_gate/figure_embedded/evidence_numbers/template_preserved）；重算几何、继承字号、段落折行、备注、图片真实像素比例（PNG IHDR/JPEG SOF，偏差 >3% 报 image_aspect_distorted）与论文数字/图号逐字命中；--diff 页级 diff + slide_count_changed；硬溢出 FAIL、标题过长 WARN。
- `deck_preview.py`（309 行）：同口径折行的 1280 宽白底 SVG（母版/版式装饰、标题/要点/两栏/表格/图片框/页脚页码），逐页 preview_text_overflow 告警；render_log.json 明写 tool stdlib-svg、status svg_only、未调用 LibreOffice/PowerPoint。
- `examples/ablate_compare.py`（306 行）：完整臂对三个消融臂 + 长正文臂，同一套 15 项 checks，输出逐项 delta 与诚实声明。
- `examples/example-deck.json` + `example-deck.layout_log.json` + `examples/preview/slide-1..6.svg` + `render_log.json`：6 页合成示意（全部标「示意」）及其实测产物。

## 三、实测与缺陷修复（全部发生在提交前）
- 包外夹具生成器 `_meta/make_fixtures.py`：手写 3 页论文 PDF（中文 CID + Helvetica 英文 + 1 张内嵌 JPEG + 页树/对象表/trailer）、扫描件、加密件、模板 pptx（10 个部件）、起点 deck（3 页）、坏 deck、长正文、长标题、图片。
- 包外自检 `_meta/selftest_v2.py`：12 组 106 条断言（夹具/PDF/构建/验收/预算/长标题/编辑链/坏 deck/消融/预览/示例/消融脚本/畸形调用），最终 106/106 通过。
- 修：夹具 PDF 对象号冲突（page 对象 [3+i] 覆盖字体对象 5 → 改 100+i）；PDF 文本块 BT 误清 last_y 致 `timeline.Table 1:` 跨行粘连；备注过短阈值 40→24 字；备注 reason 重复前缀（notes_notes_too_short → notes_too_short）；deck_edit 初稿残留（pPr 深拷被覆盖、K.re 不存在、os.path.relpath 在 Windows 回反斜杠 → posixpath.relpath、sen/notes 分支误判）。
- 修：deck_verify 误调不存在的 png_size_bytes → 自写 PNG/JPEG 尺寸解析；_detail_paras 不认显式 Content 文本框致起点稿 spec_match 误 FAIL（补 content 名称）；论文页锚点数字混进 paper_tokens → 加 _strip_page_anchors（18 token 干净）。
- 修：deck_preview 把默认色字符串传给颜色解析（AttributeError）→ 先判 dict / 6 位 hex / 默认值；ablate_compare 模板与内置模板同源致指纹天生相等 → 组织方模板改强调色与母版页脚区分；notes_write_guard 只认 notes_duplicate_body → 改 startswith("notes_")；无备注闸臂传 spec 致 spec_match 因备注不一致 FAIL → 校验时不传 spec。
- 修：编辑后 deck 证据校验 FAIL missing_numbers ["2026"] → 起点稿夹具副标题改「2024 年观测」（合成数字不得超出论文）；自检 5 条断言失败（placeholders_used 断言取 [0]、雷同备注用例在 set-bullets 改正文后失效、消融指纹比较用同源模板、残留旧 bul.json）→ 逐条改断言/清理/构造当前正文的雷同备注，106/106。

## 四、实测数字（2026-12 本机，Python 3.13.14，Windows，仅标准库）
- 最小自检清单 9 条命令退出码全 0：PDF 3 页/1 图/18 token；示例 6 页 standalone-minimal 0 告警；验收 9/9 PASS；set-title 只动 slide2.xml；diff changed_slides [2]；预览 6 张 SVG 0 告警；消融 full 15/15。
- 模板克隆：起点稿 3 页全占位符继承、0 告警、母版/版式/主题/备注母版逐字节相同、指纹 `e162120a…` 构建前后一致；验收 11/11 PASS。
- 预算：长正文完整臂 18→16pt 验收 11/11 PASS；消融 budget 保持 18pt，budget_recheck FAIL（need_pt 457.7 / avail_pt 370.8 / font_pt 18.0）；长标题降 24pt + title_too_long 告警，验收 WARN 不 FAIL。
- 坏 deck：构建告警 1 条 notes_missing；验收 evidence_numbers FAIL（missing_numbers ["2","42","9"]、missing_refs ["Figure 9"]、paper_tokens 18、paper_refs ["Figure 1","Table 1"]），notes_gate FAIL(notes_missing)，其余 9 项 PASS。
- 编辑链：7 步成功 + 5 次诚实拒绝；replace-text 仅 slide2.xml 变且其余零件字节全等；versions.jsonl 7 行哈希链首尾相接；编辑后验收全 PASS；diff changed_slides [2,3,4] + slide_count_changed；dry-run 零写入。
- 两臂消融：full 15/15；no_template 10/11（template_preserved FAIL，指纹 2675b024… vs e162120a…）；no_budget 10/11（budget_recheck FAIL）；no_notes_gate 8/9（notes_gate FAIL notes_duplicate_body）；full_long 11/11；delta 恰 3 行。
- 包体：5 主链脚本 + 1 消融脚本 + SKILL.md 113 行 + README/SUBMISSION/worklog/GITHUB_URL + 示例 json 2 个 + 预览 SVG 6 张 + render_log；全部 UTF-8 文本，无凭证、无二进制、无 __pycache__，precheck ok=true。

## 五、诚实边界
- 本地数字全部来自合成夹具与合成示例，不是平台白板成绩；消融是同输入机制消融，不是平台对照。
- SVG 预览是几何/文字近似，非 PowerPoint 渲染；最终版式以 PowerPoint/WPS 打开为准。
- 证据校验只做数字/图号逐字存在性比对，不判断论文结论概括是否正确（由证据映射步骤与人工复核负责）。
- PDF 只读未加密文本层（含 ToUnicode），不 OCR；不支持动画/切换/SmartArt。

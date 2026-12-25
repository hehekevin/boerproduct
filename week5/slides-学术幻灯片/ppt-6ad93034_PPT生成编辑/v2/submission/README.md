# academic-deck v2 — 学术 PPT 生成与编辑 Skill

把一份论文 PDF 与页计划（`deck.json`）机械生成**可编辑的学术演示稿**，按固定意图定点编辑已有稿，并反解析验收：模板克隆保留组织方母版/版式/主题/备注母版原字节，新页文本走占位符继承；版面预算按字号阶梯自动收缩；备注闸门拦住「复述正文」；证据数字与图/表编号逐字回查论文文本；SVG 几何预览；每次编辑写 `versions.jsonl` 哈希链。**只用 Python 3 标准库**（zipfile + xml.etree + zlib + re + hashlib），零 pip 依赖。

## 能力与脚本（与题面五个突破方向一一对应）

| 方向 | 脚本 | 产出 |
|-|-|-|
| 学术页面生成 | `deck_build.py`（1817 行） | 按页计划逐页写 `slideN.xml`：title / bullets / two-col / table / bullets+figure / closing 六种版式；占位符继承（`<p:ph type idx>`，不带 `xfrm`/字号）；版面预算收缩；备注 |
| 内容编辑 | `deck_edit.py`（649 行） | 7 个定点操作：`replace-text / set-title / set-bullets / set-notes / set-figure / delete-shape / add-slide`；只改命中页零件；`versions.jsonl` 哈希链；`--dry-run` |
| 图表插入 | `deck_edit.py set-figure` + `deck_build.py` | 图片按 contain-fit 保持宽高比嵌入 `ppt/media/`，建立 `slideN.xml.rels`，图注为独立文本框 |
| 演示稿迭代 | `deck_verify.py --diff` + `versions.jsonl` | 页级 diff（版式/形状/文本/几何/图片/行表/备注变化）与逐次编辑前后 sha256 |
| 模板约束与导出渲染 | `deck_build.py`（模板克隆）+ `deck_preview.py`（309 行） | 模板母版/版式/主题/备注母版逐字节保留 + 指纹校验；SVG 几何预览（`status=svg_only`）与 `render_log.json` |
| 论文取证 | `pdf_extract.py`（673 行） | 纯标准库 PDF 抽文（Tj/TJ + ToUnicode CMap）、逐页锚点、内嵌图像直抽（JPEG/PNG）、扫描件/加密件如实登记 |
| 验收 | `deck_verify.py`（532 行） | 反解析 11 项检查：`readable / spec_match / slide_count / title_present / placeholder_used / geometry_in_page / budget_recheck / notes_gate / figure_embedded / evidence_numbers / template_preserved` |

另有不进主链的两臂对照脚本 `examples/ablate_compare.py`（306 行，15 项 checks）。全包 5 主链脚本 3980 行 + 1 消融脚本 306 行，`SKILL.md` 113 行。

## 0. 最小自检清单（2026-12 本机实测，Windows，Python 3.13.14，仅标准库）

在包根目录（`submission/`）执行：

```bash
T=/tmp/deck_selftest; rm -rf $T; mkdir -p $T
# ① 论文 PDF 抽文（退出码 0；--from-case case.json 可从题面 case 自动找第一个 .pdf）
python3 scripts/pdf_extract.py /input/paper.pdf --outdir $T/pdf
# ② 按页计划构建演示稿（退出码 0；不给 --template 用内置最小模板，给了走模板克隆）
python3 scripts/deck_build.py examples/example-deck.json $T/deck.pptx --log $T/layout_log.json
python3 scripts/deck_build.py examples/example-deck.json $T/deck_before.pptx --log $T/log2.json
# ③ 反解析验收（退出码 0；无模板/无论文时执行 9 项，示例应 9/9 PASS）
python3 scripts/deck_verify.py $T/deck.pptx --spec examples/example-deck.json --json-out $T/verify.json
# ④ 定点编辑（退出码 0；只改第 2 页 slide2.xml，写一行 versions.jsonl）
python3 scripts/deck_edit.py $T/deck.pptx set-title --slide 2 --text "背景：地表温度为什么重要（已改）" --versions $T/versions.jsonl
# ⑤ 页级 diff（退出码 0；应输出 changed_slides=[2]）
python3 scripts/deck_verify.py $T/deck_before.pptx $T/deck.pptx --diff
# ⑥ SVG 几何预览（退出码 0；6 张 SVG + render_log.json，status=svg_only）
python3 scripts/deck_preview.py $T/deck.pptx --outdir $T/previews --log $T/render_log.json
# ⑦ 两臂机制消融（退出码 0；完整臂 15/15 PASS，三个消融臂各 FAIL 1 项，delta 3 行）
python3 examples/ablate_compare.py --workdir $T/ablate --json-out $T/ablation.json
```

实测结果：9 条命令退出码全 0；①`pages 3 / figures_total 1 / warnings []`，`paper_text.txt` 含 `===== PAGE 1..3 =====` 锚点、`Figure 1: …` 与 `Table 1: …` 各占一行、18 个数字 token；② 6 页 `standalone-minimal`，0 告警，页内文本全部 `placeholder` 继承；③ `pass 9 / fail 0 / warn 0`；④ `changed_parts=["ppt/slides/slide2.xml"]`；⑤ `{"ok": true, "changed_slides": [2]}`；⑥ 6 张 SVG，`warnings_total 0`；⑦ `full 15/15`，`no_template 10/11`、`no_budget 10/11`、`no_notes_gate 8/9`，delta 恰 3 行。

说明：对示例执行 `--paper` 证据校验会如实 `FAIL`（示例表内 1.0/2.0/3.0 是合成数字，不在任何论文里），这是设计行为，不是缺陷。完整夹具（模板/起点稿/论文 PDF/扫描件/加密件/坏 deck/长正文/长标题）与 106 条断言由包外 `_meta/selftest_v2.py` 实测（106/106 通过），提交包内不携带二进制夹具。

## 1. 输入

- **论文 PDF**（运行时 `/input/*.pdf`）：`pdf_extract.py` 产出 `paper_text.txt`（带 `===== PAGE n =====` 锚点）、`manifest.json`（逐页字数、图像提示、直抽图像清单）、`figures/fig_pN_k.(jpg|png)`。加密件 → `ok:false, reason:"encrypted_pdf"`；无文本层 → `scanned:true` 并告警；读不到 → `ok:false` 带原因，均退出码 0。
- **组织方模板** `template.pptx`（可选）：`deck_build.py --template` 克隆其母版/版式/主题/备注母版。版式按名称关键词与占位符类型匹配（title / title+content / two content / 通用），找不到时按行为回退。
- **起点演示稿** `starting_deck.pptx`（可选，题面要求「在已有稿上编辑/适配」时）：先 `deck_preview.py` / `deck_verify.py` 盘点页结构，再用 `deck_edit.py` 逐页定点改，旧页字节不动。
- **页计划** `deck.json`：`deck_meta{title,audience,language,minutes}` + `slides[]`，每页 `no / role / layout / title / subtitle[] / bullets[] / columns[[],[]] / table{rows} / figure{image,caption} / notes`；`layout` 取 `title / bullets / two-col / table / bullets+figure / closing`。示例见 `examples/example-deck.json`。
- **图片**：png/jpg，路径相对 `deck.json` 或绝对路径；嵌入后按 contain-fit 居中放入指定或默认框。

## 2. 输出（`/app/output/result.json` 与落盘产物）

`result.json` 顶层：`status / deck{file,slide_count,size_in,builder,template_fingerprint} / slides[]{no,role,layout,title,claim,evidence,notes_len} / evidence_map[]{slide,claim,source,verbatim} / edit_log[]{op,slide,before_sha256,after_sha256,changed_parts} / render{status:"svg_only",files[],warnings[]} / verification{pass,fail,warn,checks[]} / uncertainty[] / changelog[]`。

落盘产物：`deck.pptx`、`layout_log.json`（`builder / template_fingerprint / layouts_available / slides[] / warnings[] / template_preserved_in_output`）、`versions.jsonl`（每行 `ts / op / slide / summary / file_sha256_before / file_sha256_after / changed_parts`）、`previews/slide-N.svg` + `render_log.json`、`verify.json`、`paper_text.txt` + `manifest.json`。

## 3. 核心设计（v2 相对 v1 的变化）

v1 基线（同仓库 `.../v1`，只读）：8 个脚本 1780 行，依赖 PyMuPDF / python-pptx / Pillow / LibreOffice / PowerPoint COM；`SKILL.md` 156 行；无两臂消融、无 SVG 预览。v2 保留旧版目录不覆盖，新建 `v2/` 重写为 5 个标准库脚本：

1. **模板克隆而非重建**：`load_parts(template)` 读出全部零件字节，原样写回母版/版式/主题/备注母版；只追加 `ppt/slides/slideN.xml`、`ppt/notesSlides/notesSlideN.xml`、`ppt/media/imageN.*`，同步更新 `[Content_Types].xml`、`ppt/_rels/presentation.xml.rels`、`ppt/presentation.xml` 的 `<p:sldIdLst>`。`template_fingerprint` 对 `slideMasters|slideLayouts|theme|notesMasters` 排序后取 sha256，构建前后逐字节可比。
2. **占位符继承**：新页文本写入对应 `<p:ph type idx>`，不带 `xfrm` 与字号，几何与字号来自 layout→master→default 的解析链（`resolve_package` 返回每形状 `geom_source ∈ {layout,master,default,slide}`）；只有预算收缩时才显式写 `sz`。
3. **版面预算**：`LADDER=[18,16,14,12,11,10]`，按文本 em 宽估行数与所需高度（行距 1.32、段后 6pt），超框则逐级降字号；标题超 2 行且 >24pt 时覆盖 24pt 并告警 `title_too_long`。实测长正文 18pt→16pt 后可放下；关掉 budget 的消融臂仍为 18pt，被验收抓出 `need_pt 457.7 > avail_pt 370.8`。
4. **备注闸门** `check_notes`：空 → `notes_missing`；<24 字符 → `notes_too_short`；>800 → `notes_too_long`；前缀复述正文 → `notes_duplicate_body`；字符集 Jaccard >0.85 → `notes_near_duplicate`。构建与编辑两处共用同一函数（编辑写入前先过闸）。
5. **定点编辑**：七种操作只重写命中形状/页的 XML，返回 `changed_parts`（实测 `replace-text` 只动 `ppt/slides/slide2.xml`，其余零件字节全等）；`add-slide --after N` 新建页后把新 `<p:sldId>` 移到第 N 页之后；`--dry-run` 不写盘；落盘前写临时包再 `os.replace`，写后重新解析自检。
6. **反解析验收 11 项**：不信任构建日志，重新从 pptx 解析几何、继承字号、备注、图片字节尺寸（PNG IHDR / JPEG SOF）与论文文本，分别判 PASS/FAIL/WARN；`budget_recheck` 硬溢出 FAIL、标题过长 WARN。
7. **证据数字逐字校验**：页面上所有数字 token（`\d+(\.\d+)?`）与 `Figure|Fig.|Table N` 必须在论文文本（去掉 `===== PAGE n =====` 锚点后）逐字命中；坏示例抓出取整 `["2","42","9"]` 与错图号 `Figure 9`。
8. **SVG 几何预览**：按同口径折行与继承几何画白底 1280 宽画板（母版装饰、标题/要点/两栏/表格/图片框/页脚页码），`render_log.json` 明写 `status:"svg_only"` 与「未调用 LibreOffice/PowerPoint 渲染，最终版式以 PowerPoint/WPS 打开为准」。
9. **两臂机制消融**：同一套 15 项 checks 跑完整臂与三个消融臂（`--ablate template` 不给模板、`--ablate budget` 关字号阶梯、`--ablate notes_gate` 关备注闸门 + 一个长正文夹具臂），输出逐项 delta 与诚实声明。
10. **退出码恒 0**：任何校验失败、参数缺失、文件读不到都写 JSON `{"ok": false, "reason": ...}` 并返回 0，结论以 `verdict`/`checks` 为准。

## 4. 判定口径（默认值）

| 项 | 口径 |
|-|-|
| 画布 | 13.3333 × 7.5 in（16:9），模板自带尺寸时以模板为准 |
| 字号阶梯 | 18 → 16 → 14 → 12 → 11 → 10 pt，地板 10pt；行距 1.32，段后 6pt |
| 标题 | 估行 > 2 且基准 > 24pt → 覆盖 24pt + `title_too_long` 告警（WARN，不 FAIL） |
| 备注 | 24–800 字符；与正文前缀相同 → `notes_duplicate_body`；字符集 Jaccard > 0.85 → `notes_near_duplicate` |
| 图片 | contain-fit 保比例居中；验收对比真实像素比例，偏差 >3% 记 `image_aspect_distorted` |
| 证据 | 数字 token 与 `Figure/Fig./Table + 数字` 须在论文文本中逐字存在；页锚点行不计 |
| 模板指纹 | `ppt/(slideMasters|slideLayouts|theme|notesMasters)/...xml` 排序后 sha256 |
| 退出码 | 恒 0；`ok / verdict` 写 JSON |

## 5. 生态十项

| 项 | 内容 |
|-|-|
| 依赖 | 仅 Python 3 标准库（`zipfile/xml.etree.ElementTree/zlib/re/json/hashlib/argparse/struct/base64`），零 pip 包，命令一律 `python3` |
| 安装 | 无需安装：把 `submission/` 挂到 `/skills/weekly-skill`（或任意目录）即可；脚本用标志文件自定位（`for d in /skills/weekly-skill /skills/* /app/submission /app; do [ -f "$d/scripts/deck_build.py" ] && S="$d/scripts" && break; done`），`deck_edit/verify/preview` 通过同目录导入 `deck_build` |
| 输入输出 | 输入 `/input` 下论文 PDF、可选模板 pptx、可选起点 pptx、页计划 deck.json、图片；产物 `/app/output/result.json` + pptx + 日志（见 §2） |
| 目标用户 | 需要把论文做成组会/答辩演示稿、又要在组织方模板约束下保持可编辑与可追溯的研究生与课题组秘书 |
| 验收 | `deck_verify.py` 11 项反解析检查（FAIL/WARN 分明）+ `examples/ablate_compare.py` 15 项两臂 checks + 包外 `_meta/selftest_v2.py` 106 条断言 |
| FAQ | ①为什么没有真实渲染？→ 沙箱无 LibreOffice/PowerPoint，SVG 是几何近似，日志明写 `svg_only`；②为什么字体没写进页里？→ 继承母版/版式，只有预算收缩才覆盖 `sz`；③为什么备注被拒？→ 见 `reason` 五种；④为什么数字被标 FAIL？→ 页面数字未在论文文本逐字出现（取整/改写了事实） |
| 限制 | 不支持动画/切换/图表对象（只表格与图片）；不解析 SmartArt、不渲染 SVG 到位图；PDF 只处理未加密文本层，不 OCR；模板版式匹配按名称关键词 + 占位符结构回退，不保证任意异形版式 |
| 失败处理 | 全脚本 `except (Exception, SystemExit)` 且退出码 0；JSON 写 `ok:false` + `reason`（`text_not_found / shape_not_found / slide_out_of_range / image_not_found / bullets_file_not_found / template_not_found / notes_* / encrypted_pdf / read_failed`）；编辑失败不落盘、不写 versions 行 |
| 复用 | `deck_edit.py` 的 7 个操作可用于任意符合 OOXML 的 pptx；`deck_verify.py` 可独立验收他人产物；`pdf_extract.py` 可单独用于任何文本层 PDF 取文；`ablate_compare.py` 可复跑两臂 delta |
| 版本 | 2.0.0（2026-12）；相对 v1：纯标准库重写（去 PyMuPDF/python-pptx/Pillow/LibreOffice/PowerPoint COM）、模板克隆与占位符继承、预算阶梯、备注闸门、7 个编辑操作 + versions 哈希链、11 项反解析验收、SVG 预览、两臂消融、退出码恒 0；归档 `week5/slides-学术幻灯片/ppt-6ad93034_PPT生成编辑/v2` |

## 6. 边界（诚实声明）

- 本地实测数字均来自合成夹具（`_meta/fixtures/`）与合成示例（`examples/example-deck.json`），**不是平台白板成绩**；消融是同输入机制消融，不是平台对照。
- `deck_preview.py` 输出的 SVG 是几何/文字近似预览，不是 PowerPoint 渲染结果；字体度量按字符宽度近似，最终版式以 PowerPoint/WPS 打开为准。
- `examples/example-deck.json` 与 `examples/preview/*` 均为合成示意，不预置任何正式答案；页面数字一律标注「示意」。
- 证据校验只做「数字/图号逐字存在」的机械比对，不判论文结论是否被正确概括；语义准确性由 `SKILL.md` 的证据映射步骤与人工复核负责。
- `pdf_extract.py` 只读未加密、有文本层（或带 ToUnicode CMap）的 PDF；扫描件标记 `scanned:true` 不 OCR；加密件返回 `encrypted_pdf` 不再尝试。

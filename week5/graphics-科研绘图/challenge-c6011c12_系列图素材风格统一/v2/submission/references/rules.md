# series-figure-style-unify v2 · 规则与字段参考（references/rules.md）

本文件是 `SKILL.md` 的展开说明：所有规则都已固化在 `scripts/case_probe.py` 与 `scripts/style_engine.py` 内，运行时无需手工干预；本文件用于审阅、复核与二次开发。

## 1. 输入发现（case_probe.py）

- 递归扫描输入目录（跳过 `node_modules/.git/__pycache__/.venv/venv/submission` 与根级 `output/work/out`，最多 6 层、500 文件）。
- `case.json`：候选名 `case.json / case_input.json / input.json / task_case.json / meta.json`，或任意含 `case_id / output_contract / figures / files` 等键的 JSON；多候选时优先 `case.json` 与最浅路径，并记 `ambiguous_case_files`。
- `style.json` / `assets_map.json` / `terms.csv`：按文件名候选集合或内容特征识别（调色板/字体键；素材映射键；首个含 `term/gloss` 的 CSV）。
- **契约解析** `output_contract`（别名 `outputContract / output_contract_fields / contract / required_outputs / required_fields / output_requirements / output_schema / result_schema / result_contract / outputs`）：
  - list[str] 或 list[{"name"|"field"|"key"|"id"|"path"}] → 字段名列表；
  - dict：优先取 `fields / required / required_fields / keys / properties / outputs`；否则用全部非 `_` 开头的键；
  - 字符串：按逗号/换行/分号/空白切分。
  - 最终 `contract_fields` = 契约字段 + `case_id, status, result, evidence, uncertainties` + `style_config, unified_figures, asset_mapping, compliance_checks, exceptions`（去重）。
- **系列图 vs 素材**：`assets_map` 命中的 SVG 为素材；`case.figures/files/series/inputs/drawings/images` 列出的为系列图；其余 SVG 全作系列图。无映射时，被 `href` 引用或位于 `assets/materials/library/icons/symbols` 目录下的 SVG 视为素材。
- **素材映射解析** `extract_pairs`：支持 `{object: asset}`、`{"object": "...", "asset": "..."}`、`[{"object":..,"file":..}]`、字符串 `"A: a.svg" / "A = a.svg" / "A -> a.svg"`、父键作对象名等形态。

## 2. 样式配置（style_engine.py build）

| 项 | 来源优先级 | 说明 |
|---|---|---|
| palette | `style.json` 调色板（`palette/colors/colors_palette/swatches/色板/配色…`）→ 自动派生 → `config.json fallback_palette` | 同名值去重；`background` 若不在调色板则加入 |
| fonts.family | `style.json` 的 family/typeface 字段 → `config.json fonts.family` | 统一写到根 `<svg>` 与所有显式 font-family |
| fonts.allowed_sizes | 角色阶梯（`title/subtitle/label/axis/tick/legend/caption` 的同义词别名：标题/坐标轴/刻度/图例/图注/标签…）或数字列表 | 原图每个不同字号就近吸附到阶梯（`size_map_from_originals`） |
| strokes.allowed | `strokes/stroke_widths/line_widths/线宽…` 的角色线宽 → 原图线宽层级派生（≤4 级）→ `config.json strokes.roles` | 原图每个不同线宽就近吸附（`width_map_from_originals`） |
| linecap / linejoin | `style.json` 或 `config.json`（默认 round） | 只对显式描边元素补齐 |
| 其它 | `icons`、`object_styles`、`rules_text` 原样记录到配置，便于复用与审阅 | 不强行改写图稿 |

## 3. 图稿统一（apply）

- 属性级处理：`fill/stroke/stop-color/flood-color/color` → 调色板最近色（CIELAB ΔE；唯一优先；`min(r,g,b) ≥ 245` → 背景色）；`font-size` → 阶梯；`font-family` → 统一字体族；`stroke-width` → 阶梯；描边补 `linecap/linejoin`。
- 内联 `style=""` 与 `<style>` CSS 文本同步做同样替换（`rewrite_css`）。
- 只改视觉属性，不改标签结构、坐标、几何属性与文字内容（术语替换除外）。
- **素材替换** `substitute_asset`：
  1. 占位匹配：`id / data-object / data-asset / aria-label / class`，以及 `g` 的可见文本或 `<title>`；归一化后与对象名或素材名完全相等，或前后缀匹配（长度 ≤ 名长 + 12）；跳过 `defs/symbol/marker/clipPath/mask/pattern` 内的元素；`g` 或带 `data-object/data-asset` 的元素优先。
  2. `g` 占位：保留 `text/tspan/title/desc` 与含文字的嵌套组，移除其余占位形状 → 插入 `transform=fit_transform(bbox, viewBox)`（等比、居中、94% 内缩）的素材包装组；补 `id`（无则用对象名）、`data-asset-used`、`data-object`。
  3. 形状占位：包成 `g`（继承原 `id` 与原 `transform`）再插入素材包装组。
  4. 素材内容用同一套配置重新着色/统一字体线宽，保证与系列图视觉一致。
- **术语替换** `load_terms / terms_pairs_for / apply_terms_to_root`：
  - 编码依次尝试 `utf-8-sig / utf-8 / gbk / latin-1`；分隔符在 `, ; \t |` 中取样本出现最多者。
  - 列别名：源列 `source/from/old/oldterm/variant/term/src/before/原词/旧词/原术语/变体/不规范/替换前/术语`；目标列 `target/to/new/newterm/unified/standard/preferred/correct/canonical/dst/after/新词/统一/规范写法/替换后/术语`；备注列 `note/comment/reason/说明/备注`；范围列 `figure/figures/file/files/applyto/scope/图稿/范围/适用`；释义列 `definition/meaning/description/explanation/定义/释义/解释/含义`。
  - 同名列同时命中源与释义时（如 `term`）按「源 = 该列、释义 = 无法区分」处理：仅在**目标列缺失**且存在释义列时判为术语表（glossary）。
  - `scope` 生效条件：为空、或含 `all/*/any/全部/所有/global/series/case/figures`、或等于 `case_id`、或等于当前 `figure_id/stem/文件名`（去扩展名）。
  - 替换按长词优先；跳过纯数字与单位；统计写入 `terms_applied`（old/new/count/figure_id）与 `manifest.terms_by_pair`。
  - glossary 模式：不改写图稿，术语条目写入 `result.terms_glossary` 与 `terms_applied.json` 的 `glossary`，并在 `notes` 说明。

## 4. 守恒与机检（check）

- 逐图：`ids_ok`、`texts_ok`（对照术语替换后的期望文字）、`elements_ok / tags`（严格模式）；素材替换模式只要求保留 id 不减、文字一致。
- 泄漏检查：输出 SVG 的颜色集合 ⊆ 调色板；字体族 == 规范字体；字号/线宽 ∈ 阶梯（容差 0.06）。
- PNG：签名 / IHDR / IDAT 可解压 / 宽高 > 0；`nonbg_ratio` 抽样说明是否空白。
- `verdict`：全部图 `ok` 且跨图四项统一 → `PASS`，否则 `WARN`；`warnings` 记录结构性提示。
- `status`：`PASS` → `success`；否则 `partial`；无图 → `failed`（并追加 `exceptions: no_figure_produced`）。

## 5. result.json 结构

- 顶层：`case_id, status, result{...}, evidence[], uncertainties[], changelog[]` + 契约字段（`style_config, unified_figures, asset_mapping, compliance_checks, exceptions` 及未知字段的语义映射）。
- `result.unified_figures[]`：`figure_id, source, svg, png, width, height, node_count_before/after, conserved, changes{colors_mapped,fonts_changed,sizes_mapped,strokes_mapped,css_blocks,terms_replaced}, asset_substitutions[], terms_by_pair{}, png_preview{}, errors[]`。
- `result.style_config`：可直接复用的配色/字体/线宽/画布/预览配置（含 `apply_policy` 说明）。
- `result.asset_mapping`：`object_to_asset{}`、`asset_files{obj:{ref,stem,used_in,available}}`、`expected_missing[]`、`reuse_rule`。
- `result.compliance_checks`：`verdict, summary, cross_figure, per_figure[], assets, terms, warnings, checks[]`。
- `evidence[]`：逐图源文件与产物 sha256、预览尺寸与非白占比、守恒结果、变更计数。
- `uncertainties[]`：校验问题、术语未命中、额外契约字段、PNG 预览非 ASCII 示意等如实记录。

## 6. 失败处理与限制

- 单图解析失败：复制原文件 + 占位预览 PNG + `exceptions: parse_failed`。
- 素材映射未找到文件：记 `assets_expected[].missing`、占位保留、`exceptions: asset_missing`。
- 未匹配到占位：`notes: asset_not_used`（不臆造替换）。
- PNG 预览为软件光栅化近似：不支持 `image`/滤镜/clipPath；CJK 等非 ASCII 字形画实心块并在 `uncertainties` 标注，精确文字以 SVG 为准。

---
name: series-figure-style-unify
description: 系列科研图稿的素材复用与风格统一。读取 /input 下的 series SVG、case.json 及可选 style.json / assets_map.json / terms.csv，用纯标准库确定性引擎统一配色、字体、字号、线宽与图标画法，按素材映射替换指定对象占位（保留外层 id 与文字），按术语表替换标签用词，输出可编辑 SVG + PNG 预览 + 可复用 style_config.json / asset_mapping.json + 满足 output_contract 的 /app/output/result.json。新增或替换图稿时复用同一份配置即可继续统一。
---

# 系列图稿的素材与风格统一（G01 · v2）

把一组已存在的系列图稿（SVG）统一到同一套视觉规则下：**只改视觉属性、不造科学内容**；对象占位按 `assets_map` 换成给定素材；标签用词按 `terms.csv` 统一；产出可编辑 SVG、PNG 预览、可复用样式配置与 `result.json`。
引擎完全离线、零第三方依赖（Python 3 标准库），不需要外部渲染器或生图模型；不联网、不调用任何付费/外部服务。

## 0. 定位脚本目录（验证式命中，禁止 `find | head -1`）

```sh
SK=""
for d in /skills/weekly-skill "$PWD" /app/submission /app/skills/weekly-skill /skills/series-figure-style-unify; do
  if [ -f "$d/scripts/style_engine.py" ] && [ -f "$d/scripts/case_probe.py" ] && [ -f "$d/config.json" ]; then SK="$d"; break; fi
done
if [ -z "$SK" ]; then for d in /skills/* /app/skills/*; do
  if [ -f "$d/scripts/style_engine.py" ] && [ -f "$d/config.json" ]; then SK="$d"; break; fi; done; fi
echo "SK=$SK"; [ -n "$SK" ] || echo "SKILL_DIR_NOT_FOUND"
```

运行时输入：`/input/case.json`、`/input/task.md` 与同目录/子目录下的图稿、`style.json`、`assets_map.json`、`terms.csv`（路径以题面为准，均可用 `--input` 指定）。
输出：`/app/output/`（SVG、PNG、`style_config.json`、`asset_mapping.json`、`terms_applied.json`、`style_check.json`、`result.json`），中间件：`/app/work/`。

## 1. 五步流程（全部命令 `python3`，退出码恒 0，结论看 JSON）

**Step 0 侦察 + 落骨架（先保命，任何情况都有合法 result.json）**

```sh
python3 "$SK/scripts/case_probe.py" --input /input --work /app/work --out /app/output --case-id "${CASE_ID:-}"
```

发现 `case.json` / `style.json` / `assets_map.json` / `terms.csv` / 系列图与素材 SVG，宽容解析 `output_contract`（list、dict、嵌套、字符串均可），写 `work/case_index.json`（`contract_fields`、`figures`、`asset_files`、`notes`）并先落 `out/result.json` 骨架。

**Step 1 建样式配置**

```sh
python3 "$SK/scripts/style_engine.py" build --index /app/work/case_index.json --out /app/work/style_config.json --defaults "$SK/config.json"
```

`style.json` 的调色板/字体/字号/线宽优先，缺省用 `config.json` 兜底；无 `style.json` 时按图稿颜色分布自动派生调色板。输出含 `palette`、`fonts{family, roles, allowed_sizes, size_map_from_originals}`、`strokes{roles, allowed, width_map_from_originals}`、`canvas`、`preview` 与 `apply_policy`。

**Step 2 统一图稿（改属性 + 换素材 + 换术语）**

```sh
python3 "$SK/scripts/style_engine.py" apply --index /app/work/case_index.json --config /app/work/style_config.json --out /app/output --work /app/work
```

每张图写出 `/app/output/<stem>.svg` 与 `<stem>.png`，并记录 `work/figures_manifest.json`（逐图变更计数、素材替换、术语替换、守恒检查、预览元数据）。

**Step 3 机检**

```sh
python3 "$SK/scripts/style_engine.py" check --index /app/work/case_index.json --config /app/work/style_config.json --out /app/output --work /app/work
```

写 `work/style_check.json`：逐图守恒（id、文字、元素）、调色板泄漏、字体族/字号/线宽越界、PNG 合法性，给出 `verdict: PASS|WARN` 与 `summary`。

**Step 4 合成结果**

```sh
python3 "$SK/scripts/style_engine.py" result --index /app/work/case_index.json --config /app/work/style_config.json --work /app/work --out /app/output/result.json
```

把契约字段同时写入 `result.json` 顶层与 `result` 子对象（`case_id`、`status`、`style_config`、`unified_figures`、`asset_mapping`、`compliance_checks`、`exceptions`；未知字段按语义映射），并另存 `style_config.json` / `asset_mapping.json` / `terms_applied.json` / `style_check.json`。

**一步到位（等价于 Step 0–4，推荐默认用）**

```sh
python3 "$SK/scripts/style_engine.py" run --input /input --out /app/output --work /app/work --defaults "$SK/config.json"
```

## 2. 判断规则（引擎内固定，可解释）

- **配色**：以 `style.json` 调色板为目标；其余颜色按 CIELAB 最近色归并（优先未占用色，近白→背景色）；属性、`style=""` 内联样式与 `<style>` CSS 同步处理。
- **字体**：统一为单一 `font-family`（写到根 `<svg>` 及所有显式声明处）；**字号**按原图字号就近吸附到角色阶梯；**线宽**就近吸附到线宽阶梯；描边加 `linecap/linejoin`。
- **素材替换**：`assets_map` 的「对象 → 素材 SVG」；在图稿中按 `id` / `data-object` / `data-asset` / `class` / 文本标签（归一化后精确或前后缀匹配）定位占位，移除占位形状并插入素材内容，按占位包围盒**等比缩放**（`fit_transform`，留 6% 内边距）；占位组内的 `<text>`、占位 `id` 与 `data-object` 保留；标注 `data-asset-used`。
- **术语替换**：`terms.csv` 支持逗号/分号/制表符与 BOM，表头别名（source/old/原词… → target/new/规范写法…；scope/图稿…）；`scope` 为空、`all`/`*`、等于 `case_id` 或当前图名/文件名时生效；只改 `text/tspan/textPath/title/desc`，不动数字与单位。只有「术语+释义」两列时识别为术语表（`glossary`），仅作为参考输出、不改写图稿。
- **守恒**：无素材替换时 id 集合、文字集合、元素数与标签分布必须与原图完全一致；有素材替换时，除被替换掉的占位形状 id 外，其余 id 只增不减、文字集合等于「术语替换后的期望文字」。
- **降级**：某张 SVG 解析失败时按原样复制并写一张占位预览 PNG，异常如实写入 `exceptions` 与 `uncertainties`，其余图照常统一。
- **status**：全部图 PASS → `success`；有 WARN/部分图失败 → `partial`；一张图都没产出 → `failed` 并记 `no_figure_produced`。

## 3. 新增或替换图稿时继续复用

1. 沿用已确认的 `style_config.json`（`/app/output/style_config.json` 或 `work/style_config.json`）与 `asset_mapping.json` 中的 `object_to_asset`；
2. 新图放进同一输入目录（或 `--input` 指向新目录），再执行：
   `python3 "$SK/scripts/style_engine.py" run --input <新目录> --out <新输出目录> --work <新work> --defaults "$SK/config.json"`；
3. 新图里的占位只要沿用同样的对象名（`id`/`data-object`/标签）就会自动换用同一素材；配色/字体/字号/线宽自动吸附到已确认配置。

## 4. 硬约束与自检

- 不手改 SVG 文本、不臆造科学内容/数据/图例、不虚构执行结果；不写入任何账号、令牌、密钥。
- 全部命令写 `python3`；零外部依赖；任何失败路径也先产出合法 `result.json`，退出码恒 0，以 JSON 的 `ok/status/verdict/exceptions` 为准。
- 交付前核对（均应 exit 0）：
  `python3 "$SK/scripts/selftest.py"`（合成样例自检 ≥80 断言，末行 `SELFTEST_RESULT: PASS`）；
  `python3 -m json.tool /app/output/result.json > /dev/null`；
  `ls /app/output/*.svg /app/output/*.png`；`cat /app/work/final_summary.json`。
- 产物必查：`result.json` 有 `case_id` 与全部 `contract_fields`；每张图有 `.svg` 与 `.png`；`style_check.json` 的 `verdict` 与 `exceptions` 如实反映问题。

## 5. 已知限制（如实说明）

- PNG 预览由内置软件光栅化器绘制：支持常见形状与 `path`/变换/`use`，忽略 `image`、滤镜、clipPath；非 ASCII 字形（如中文）在 PNG 中以实心块示意，精确文字以可编辑 SVG 为准（`result.json.uncertainties` 会记录数量）。
- 不支持位图级重绘、不生成新的科学内容；渐变、图案填充在 PNG 预览里近似为单色。
- 素材替换基于占位标识匹配；若图稿没有任何可识别的对象标识，会在 `notes` 记录 `asset_not_used` 并保留原占位。

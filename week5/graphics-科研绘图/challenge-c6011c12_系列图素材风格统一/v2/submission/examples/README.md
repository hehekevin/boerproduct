# examples/ · 合成示意（不是正式答案，也不是平台测试案例的产物）

> 声明：本目录下所有输入与产物均为**自造合成样例**，仅用于展示「输入长什么样 → 引擎会产出什么」。
> 它们不代表本题任何真实测试案例，也不构成预置答案；真实案例的图稿请在平台运行时由 `/input` 提供。

## example-input/（合成输入）

- `input/case.json`：契约 `output_contract`（字段列表）与 `figures` 列表。
- `input/series/series_a.svg`、`series_b.svg`：两张风格不一致的合成系列图（字体、字号、线宽、配色各异；`series_a` 含 1 个 `data-object="sample_tube"` 占位）。
- `input/series/style.json`：目标调色板、字体族、字号阶梯、线宽阶梯。
- `input/series/assets_map.json` + `sample_tube.svg`：对象 → 素材映射与素材本身。
- `input/series/terms.csv`：BOM + 分号分隔的术语替换表（`未标注管→样品管`、`反应时间→孵育时间`，scope=all）。

## example-output/（由真实脚本运行生成的产物，仅收录文本；PNG 预览未收录）

生成命令（在示例输入目录的上一级运行）：

```sh
python3 scripts/style_engine.py run --input <input> --out <out> --work <work> --defaults config.json
```

- `series_a.svg` / `series_b.svg`：统一后的可编辑 SVG（占位已替换为 `sample_tube` 素材，术语已替换，id/文字/结构保留）。
- `style_config.json`：可复用样式配置（调色板、字体、字号阶梯、线宽阶梯与映射表、`apply_policy`）。
- `asset_mapping.json`：可复用素材映射（`object_to_asset`、每个素材被用在哪张图）。
- `terms_applied.json`：术语替换明细。
- `style_check.json`：机检报告（`verdict: PASS`、逐图守恒、跨图统一性）。
- `result.json`：最终结果（顶层 + `result` 子对象双写契约字段）。

说明：示例 JSON 中的路径已统一归一化为 `/app/output`、`/app/work`、`/input` 以便阅读（生成时为本机临时目录）；示例产物对应的 PNG 预览在生成时已通过校验，但 PNG 属二进制、按提交规则不放入本包。

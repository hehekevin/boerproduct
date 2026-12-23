# series-figure-style-unify（v2）— 科研绘图·系列图的素材与风格统一 Skill

把一组风格不一致的系列科研图稿（SVG）统一到同一套视觉规则下：**只改视觉属性、不造科学内容**；按 `assets_map` 把指定对象占位换成给定素材 SVG（等比缩放、保留占位 id 与文字）；按 `terms.csv` 统一标签用词；输出可编辑 SVG + PNG 预览 + 可复用样式配置 + 满足 `output_contract` 的 `result.json`。

> v2 定位：**纯标准库确定性引擎 + 先落骨架 + 任何失败也交付合法 result.json**。相对 v1（attempt 141515 = 0.0 failed，重放未跑完）做四处结构修复：
> ① 把「逐图读 SVG、手改、调外部渲染器」改为 **一套纯 Python 3 标准库引擎**（`case_probe.py` + `style_engine.py`），不依赖 cairosvg/rsvg/inkscape/chromium，不联网，确定可重放；
> ② PNG 预览改为 **内置软件光栅化器**（8×8 位图字体，非 ASCII 字形画实心块并在 `uncertainties` 如实登记），不再走可能失败的外部回退链；
> ③ Step 0 先落**合法 result.json 骨架**，任何异常路径（无图、坏 SVG、空目录、错参）退出码恒 0、结论写入 JSON；
> ④ 新增素材占位匹配/等比缩放、术语表多编码多分隔符与 `scope` 规则、守恒与统一性机检、`config.json`、`selftest.py`（89 项断言）、`references/rules.md`、`SUBMISSION.md`、`RUN_RECORD.md`、合成 `examples/`。

## 1. 目录结构

```
submission/
├── SKILL.md                 入口：YAML frontmatter、验证式定位脚本、五步命令、判断规则、复用方式、硬约束与限制（105 行）
├── config.json              兜底配置：默认字体族/角色字号/线宽阶梯/兜底色板/预览参数/预算
├── SUBMISSION.md            提交说明：好任务 / 好作品 / 好效果
├── RUN_RECORD.md            运行记录（输入、配置、过程、证据、缺失、状态）
├── README.md                本文件
├── worklog.md               版本与开发留档
├── GITHUB_URL.txt           GitHub 公开链接（第一行）+ 仓库相对路径（第二行）
├── references/rules.md      规则与字段参考：输入发现、契约解析、样式优先级、素材匹配、术语表、守恒判定、result 结构、失败处理
├── scripts/
│   ├── case_probe.py        Step 0：发现输入、宽容解析 output_contract、区分图稿/素材、落 result.json 骨架
│   ├── style_engine.py      核心引擎：build / apply / preview / check / result / run
│   └── selftest.py          黑盒端到端自检：9 组合成场景、89 项断言（--keep / --verbose）
└── examples/
    ├── README.md            合成示意声明与运行说明
    ├── example-input/       合成输入（case.json、style.json、assets_map.json、terms.csv、3 个 SVG）
    └── example-output/      真实引擎产物（result.json、style_config.json、asset_mapping.json、terms_applied.json、style_check.json、2 个 SVG；PNG 未随包）
```

## 2. 依赖与安装

- 运行时：`python3`（3.8+，**仅标准库**：`xml.etree.ElementTree`、`json`、`csv`、`re`、`zlib`、`struct`、`argparse`、`hashlib`、`os`、`shutil`）；无第三方包、无联网、无外部渲染器。
- 安装：Harbor 把本包挂到 `/skills/weekly-skill`；本地复现只需保持 `scripts/` 同目录。
- 脚本定位（验证式命中，禁止 `find | head -1`）：

```bash
SK=""
for d in /skills/weekly-skill "$PWD" /app/submission /app/skills/weekly-skill /skills/series-figure-style-unify; do
  if [ -f "$d/scripts/style_engine.py" ] && [ -f "$d/scripts/case_probe.py" ] && [ -f "$d/config.json" ]; then SK="$d"; break; fi
done
if [ -z "$SK" ]; then for d in /skills/* /app/skills/*; do
  if [ -f "$d/scripts/style_engine.py" ] && [ -f "$d/config.json" ]; then SK="$d"; break; fi; done; fi
```

## 3. 输入与输出

| 项 | 说明 |
|---|---|
| 输入 | `/input/case.json`（`case_id`、`output_contract`、`figures`、可选 `asset_mapping`）、`/input/task.md` 及同目录/子目录下的系列图 SVG、`style.json`、`assets_map.json`、素材 SVG、`terms.csv`（全部可用 `--input` 指定） |
| 中间产物 | `/app/work/case_index.json`（`contract_fields`、`figures`、`asset_files`、`notes`、`errors`）、`/app/work/style_config.json`、`/app/work/figures_manifest.json`、`/app/work/style_check.json`、`/app/work/final_summary.json` |
| 输出 | `/app/output/<stem>.svg` + `<stem>.png`（每张图各一份）、`/app/output/style_config.json`、`asset_mapping.json`、`terms_applied.json`、`style_check.json`、`/app/output/result.json` |

`result.json` 关键字段（契约字段同时写顶层与 `result` 子对象）：

- `case_id`、`status`（`success` / `partial` / `failed`）、`result`
- `unified_figures[]`：`figure_id`、`source`、`svg`、`png`、`width/height`、`node_count_before/after`、`conserved`、`changes`（colors_mapped/fonts_changed/sizes_mapped/strokes_mapped/css_blocks/terms_replaced）、`asset_substitutions[]`
- `style_config`、`asset_mapping`（`object_to_asset`、`asset_files` 被用在哪张图、`reuse_rule`）
- `compliance_checks`（`verdict`、`summary`：`conservation_all_ok`、`palette_uniform`、`font_uniform`、`size_uniform`、`stroke_uniform`、`png_all_valid`、distinct_* 前后）、`exceptions`、`uncertainties`、`evidence`（源/产物 sha256）、`changelog`

## 4. 快速上手

```bash
# 一步到位（等价于 Step 0–4，推荐）
python3 "$SK/scripts/style_engine.py" run --input /input --out /app/output --work /app/work --defaults "$SK/config.json" --case-id "${CASE_ID:-}"

# 或分步：
python3 "$SK/scripts/case_probe.py" --input /input --work /app/work --out /app/output --case-id "${CASE_ID:-}"
python3 "$SK/scripts/style_engine.py" build  --index /app/work/case_index.json --out /app/work/style_config.json --defaults "$SK/config.json"
python3 "$SK/scripts/style_engine.py" apply  --index /app/work/case_index.json --config /app/work/style_config.json --out /app/output --work /app/work
python3 "$SK/scripts/style_engine.py" check  --index /app/work/case_index.json --config /app/work/style_config.json --out /app/output --work /app/work
python3 "$SK/scripts/style_engine.py" result --index /app/work/case_index.json --config /app/work/style_config.json --work /app/work --out /app/output/result.json
```

## 5. 最小自检清单（逐条实测通过）

```bash
python3 scripts/selftest.py                                        # 期望末两行：SUMMARY: 89 PASS / 0 FAIL ；SELFTEST_RESULT: PASS
python3 -m py_compile scripts/case_probe.py scripts/style_engine.py scripts/selftest.py
python3 -m json.tool examples/example-output/result.json > /dev/null
python3 scripts/style_engine.py build --index <work>/case_index.json --out /tmp/style_config.json --defaults config.json
```

- `selftest.py` 覆盖 9 组场景：F1 两图标准契约、F2 三图嵌套样式（colors 数组/字号数值/线宽表）、F3 素材替换 + 术语替换（BOM/分号 CSV、scope=case_id 与 all）、F4 逗号 CSV + scope=单图文件名、F5 术语表模式（不改文字）、E1 无 style/case 默认派生、E2 截断坏 SVG 降级（partial/WARN/parse_failed/降级 PNG）、E3 未知契约字段双写 + 空目录 failed + 不存在目录 + 错参（全部 rc=0）、E4 probe→build→apply→check→result 分步链路。

## 6. FAQ

1. **没有 `style.json` 怎么办？** 引擎按所有图稿（含素材 SVG）的颜色分布自动派生调色板，字体族/字号/线宽用 `config.json` 兜底；已由 selftest E1 与 F2 验证。
2. **`output_contract` 写的是 dict / 嵌套 / 未知字段？** `case_probe` 宽容解析（list、dict、`{"required_fields":[…]}`、字符串），契约字段同时写顶层与 `result` 子对象；未知字段按语义映射并在 `uncertainties` 登记（E3 实测 `radar_plot`/`my_custom_metric` 双写）。
3. **素材替换按什么匹配？** `assets_map` 的对象名按 `id` / `data-object` / `data-asset` / `class` / 文本标签（归一化后精确或前后缀）定位占位，移除占位形状并插入素材内容，按占位包围盒等比缩放（`fit_transform`，留 6% 内边距），保留占位 `id` 与组内 `<text>`，标 `data-asset-used`。无任何标识时在 `notes` 记 `asset_not_used` 并保留原占位。
4. **术语替换支持哪些格式？** 逗号/分号/制表符分隔、UTF-8（含 BOM）、表头别名（source/old/原词 → target/new/规范写法；scope/图稿）；`scope` 空、`all`/`*`、等于 `case_id` 或当前图名/文件名时生效；只改 `text/tspan/textPath/title/desc`，不动数字与单位。只有「术语+释义」两列时识别为术语表（`glossary`），仅作参考随结果输出、不改写图稿。
5. **某张 SVG 坏了会不会整包失败？** 不会。坏图按原样复制并写一张占位预览 PNG，`exceptions` 记 `parse_failed`，其余图照常统一，`status=partial`、`verdict=WARN`（E2 实测）。
6. **`status` 与 `verdict` 怎么判定？** 全部图 PASS → `success`；有 WARN 或部分图失败 → `partial`；一张图都没产出 → `failed` 并记 `no_figure_produced`（E3 实测）。退出码在所有路径恒 0，结论看 JSON。
7. **新增或替换图稿怎么复用？** 沿用已确认的 `style_config.json` 与 `asset_mapping.json` 的 `object_to_asset`，把新图放进输入目录重跑 `run`，占位符号沿用同名对象即自动换用同一素材，配色/字体/字号/线宽自动吸附到已确认配置。
8. **PNG 里的中文为什么是方块？** 内置软件光栅化器只有 8×8 位图字体，非 ASCII 字形画实心块示意，精确文字以可编辑 SVG 为准，`result.json.uncertainties` 会记录 `nonascii_glyphs` 数量。

## 7. 已知限制

- PNG 预览为内置软件光栅化近似：支持常见形状与 `path`/变换/`use`，忽略 `image`、滤镜、`clipPath`，渐变/图案近似为单色；非 ASCII 字形为实心块。
- 不支持位图级重绘，不生成新的科学内容、数据、坐标或图例。
- 素材替换依赖可识别的对象标识；仅靠语义暗示的对应关系需在 `assets_map` 中显式给出对象名。
- 不预置、不虚构任何分数或 A/B 结果；`examples/` 为自造合成示意，不是任何固定案例的答案；包内不含二进制文件（PNG/PDF 等）。

## 8. 失败处理

| 场景 | 处置 | 机检/记录 |
|---|---|---|
| result.json 不可解析/缺字段 | 先由骨架保底，再补全；退出码 0 | `exceptions` / `uncertainties` |
| 某张 SVG 截断或无法解析 | 原样复制 + 占位 PNG，其余图照常 | `parse_failed`、`status=partial`、`verdict=WARN` |
| 输入目录为空 | 仍写合法 `result.json` | `status=failed`、`no_figure_produced` |
| 输入目录不存在 | 仍写合法 `result.json`（failed） | `inputs_missing` / `status=failed` |
| 无 `style.json` | 按图稿颜色派生调色板 + `config.json` 兜底 | `notes` 记录派生来源 |
| 素材无匹配占位 | 保留原占位，不臆造替换 | `notes: asset_not_used` |
| `terms.csv` 为术语表两列 | 只读参考，不改写图稿文字 | `terms_glossary` 随结果输出 |
| 未知子命令/未知参数/未给参数 | 退出码 0、打印用法或 `ok=false` | 不抛栈 |

## 9. 复用与扩展

- **换案例**：只换 `/input` 内容与 `--input` 路径；`case.json` 的 `figures` 与子目录自动发现适配 2 图/3 图及任意图数。
- **改默认策略**：调 `config.json`（字体族、角色字号、线宽阶梯、兜底色板、预览参数、预算 44 请求 / 650 秒）。
- **扩规则**：`style_engine.py` 顶部常量（调色板角色、字号/线宽阶梯、字体别名）与 `references/rules.md` 同步维护，新增规则同时补 `selftest.py` 用例。
- **评委/同事复现**：在 `submission/` 下跑 `python3 scripts/selftest.py` 一条命令即可（不联网、不依赖外部文件）。

## 10. 版本与来源

| 版本 | 日期 | 变更 | 平台 attempt / 分 |
|---|---|---|---|
| v1 | 2026-12-04 | 最小版：SKILL + `style_unify.py`（构建配置+校验）+ `render_svg.py`（外部渲染回退链）+ 1 个示例 | 141515（xingyao，workbuddy-agent + glm-5.3-flash）= 0.0（failed） |
| v2 | 2026-12-22 | 纯标准库确定性引擎（`case_probe.py` + `style_engine.py`）+ 软件光栅 PNG 预览 + 素材替换/术语表/守恒机检 + `config.json` + `references/rules.md` + `selftest.py`（89 项）+ `SUBMISSION.md`/`RUN_RECORD.md` + 合成 `examples/`；SKILL 105 行 | 待提交（本包） |

- 本包内容全部为原创文本与标准库代码；`examples/` 与 `RUN_RECORD.md` 中的样例均为自建合成数据（虚构）。
- 公开题面：科研绘图｜G01 系列图的素材与风格统一（challenge `challenge-c6011c12`）。

# RUN_RECORD.md — 运行记录（公开材料下的实际运行）

本文件记录一次**完整、可复现的实际运行**：输入、配置、过程、输出、证据、缺失与状态，用于核验本 Skill 的加载、执行与产物形态。

## 1. 运行标识与环境

| 项 | 值 |
|---|---|
| 运行编号 | RUN-2026-12-22-G01-v2 |
| 时间 | 2026-12-22（北京时间） |
| 环境 | Windows 11，`python3`（3.13.x，仅标准库；无第三方包、无联网、无外部渲染器） |
| 执行脚本 | `scripts/case_probe.py`（2.0）、`scripts/style_engine.py`（2.0）、`scripts/selftest.py`（v2） |
| 执行模型（提交配置） | `glm-5.3-flash`（harness：`workbuddy-agent`，平台 CLI 记录）；本记录的引擎运行不含模型调用 |
| 随机设置 | 引擎全确定性（无随机组件）；`selftest.py` 仅临时目录名随机，不影响断言 |
| 工作目录 | 合成输入的 `input/`、中间产物 `work/`、产物 `out/` |

## 2. 输入（如实说明：公开数据集只含清单，不含 SVG 本体）

- 公开数据集 `paper2arm-task-challenge-c6011c12-86d907f2@1` 的 `public-manifest.json` 只打包了 5 个文件：`public-manifest.json` 与 `resources/cases/01-01…01-04/input_manifest.json`（4 份输入清单）。
- 4 份 `input_manifest.json` 只列出各案例的文件名，**未提供任何 SVG 图稿本体、`style.json`、`assets_map.json`、素材 SVG 或 `terms.csv` 内容**：
  - `01-01`：`series_a.svg`、`series_b.svg`、`style.json`（2 图）
  - `01-02`：`series_a.svg`、`series_b.svg`、`series_c.svg`、`style.json`（3 图）
  - `01-03`：`series_a.svg`、`series_b.svg`、`style.json`、`assets_map.json`、`sample_tube.svg`、`incubator.svg`、`plate_reader.svg`（2 图 + 3 素材）
  - `01-04`：`series_a.svg`、`series_b.svg`、`style.json`、`terms.csv`（2 图 + 术语表）
- 因此本次运行使用**自建合成输入**，严格按上述 4 组布局（文件名、子目录、图数、素材/术语配置）构造；另加两组自造场景覆盖无样式派生与术语表模式。
- 合成输入由 `scripts/selftest.py` 与验证脚本运行时在临时目录生成（包内不携带任何真实案例答案，不携带二进制）。

## 3. 过程与输出

### 3.1 一步到位运行（推荐入口）

```bash
python3 scripts/style_engine.py run --input <input> --out <out> --work <work> --defaults config.json --case-id <CASE_ID>
```

等价于 Step 0–4：`case_probe.probe` → `build_style_config` → `apply_all`（逐图 SVG+PNG）→ `check_all` → `build_result`，落 `work/final_summary.json`。

### 3.2 按 4 组公开布局实测（合成输入，真实引擎）

`_verify4.py` 按 `01-01…01-04` 布局各造一组输入并运行 `run`，结果均为 `rc=0`、`status=success`、`verdict=PASS`、`exceptions=[]`：

| 案例 | 图数 | SVG/PNG | 契约字段（顶层/子对象） | 守恒 | 统一性（色/字体/字号/线宽） | 素材 | 术语替换 | 结论 |
|---|---|---|---|---|---|---|---|---|
| 01-01 | 2 | 2 / 2 | 无缺失 | PASS | 10→5 色；字体 1；字号 3 档；线宽 1 档；全 PASS | 0 | 0 | ok |
| 01-02 | 3 | 3 / 3 | 无缺失（嵌套 `required_fields`） | PASS | 11→6 色；字体 1；字号 4 档；线宽 3 档；全 PASS | 0 | 0 | ok |
| 01-03 | 2 | 2 / 2 | 无缺失 | PASS | 17→6 色；字体 1；字号 3 档；线宽 2 档；全 PASS | 4 处（sample_tube×2、incubator、plate_reader） | 2 条 | ok |
| 01-04 | 2 | 2 / 2 | 无缺失 | PASS | 7→5 色；字体 1；字号 2 档；线宽 1 档；全 PASS | 0 | 3 条（scope=all/单图） | ok |

`VERIFY4_RESULT: PASS`。PNG 均通过签名与尺寸校验（640×420 / 560×380 / 500×320 等）。

### 3.3 合成示意案例（随包 `examples/`）

`examples/example-input` 经 `run --defaults config.json --case-id example-01` 得 `examples/example-output`：

- `status=success`、`compliance_checks.verdict=PASS`；
- 2 张 SVG + 2 张 PNG（PNG 已校验、按规则不入包）；
- `distinct_colors 9→5`、`distinct_fonts_after=1`、`distinct_sizes_after=2`、`distinct_widths_after=1`、`conservation_all_ok=true`、`palette/font/size/stroke_uniform` 全 true、`png_all_valid=true`；
- 素材替换 1 处（`sample_tube`，位置匹配 `object`，等比 `scale(0.94000)`，保留占位 `id=node-tube` 与文字）；
- 术语替换 3 处（`未标注管→样品管`、`反应时间→孵育时间`×2，BOM+分号 CSV）；
- `uncertainties` 如实记录 `nonascii_glyphs: 24`（PNG 中非 ASCII 字形以实心块示意）。

### 3.4 自检（同一套脚本）

```bash
python3 scripts/selftest.py
```

真实输出末两行：

```
SUMMARY: 89 PASS / 0 FAIL
SELFTEST_RESULT: PASS
```

覆盖 9 组场景：F1 两图标准契约、F2 三图嵌套样式、F3 素材替换 + 术语替换、F4 逗号 CSV + scope 文件名、F5 术语表模式（不改文字）、E1 无样式默认派生、E2 截断坏 SVG 降级（partial/WARN/parse_failed/降级 PNG）、E3 未知契约字段双写 + 空目录 failed（no_figure_produced）+ 不存在目录 + 零参/未知子命令/未知参数（全部 rc=0）、E4 probe→build→apply→check→result 分步链路。

### 3.5 编译与退出码审计

- `python3 -m py_compile scripts/case_probe.py scripts/style_engine.py scripts/selftest.py` → `PY_COMPILE_OK`。
- 退出码：`case_probe.py`、`style_engine.py` 的 `main()` 统一 `try/except → sys.exit(0)`；`selftest.py` 末行 `sys.exit(0)`；无任何 `return 1` / `exit 2` 路径。

## 4. 证据（可回查）

| 证据 | 位置 |
|---|---|
| 合成输入与真实产物（含 `result.json`、`style_config.json`、`asset_mapping.json`、`terms_applied.json`、`style_check.json`、2 个 SVG） | `examples/example-input/`、`examples/example-output/` |
| 4 组公开布局运行摘要 | 本文件 §3.2 表（开发侧 `_verify4_out.json`，随开发目录保留、不入提交包） |
| 端到端自检代码与断言 | `scripts/selftest.py` |
| 引擎与探测代码 | `scripts/style_engine.py`、`scripts/case_probe.py` |
| 规则与字段说明 | `references/rules.md` |
| 默认配置 | `config.json` |

## 5. 缺失与限制（如实记录）

1. **公开数据不含任何真实图稿/SVG/术语表内容**：4 份 `input_manifest.json` 只有文件名清单；本记录不声称对任何真实测试案例做过运行或得到过其真实产物。
2. **无模型调用的确定性运行**：§3 全部为脚本层运行，产物品质由确定性引擎与合成夹具决定，不代表执行模型的生成文本质量。
3. **未做真实 A/B 配对**：包内不填写任何 V 分或平台基准分；不宣称对照实验结论。
4. **PNG 为软光栅近似**：非 ASCII 字形为实心块、渐变/滤镜/clipPath 忽略，已在 `uncertainties` 与 SKILL §5 如实声明。
5. **历史分仅供背景**：v1（attempt 141515）在平台得 0.0（failed，重放未找到完整解）；本包为针对该失败形态的结构性重构，提交后的分数以平台出分为准，不在包内预测。
6. **开发机路径**：验证在 Windows 临时目录进行，`/app/...`、`/input/...` 路径在示例 JSON 中已归一化作展示用。

## 6. 状态

| 字段 | 值 |
|---|---|
| status | `success`（合成场景全部 PASS） |
| exceptions | 空（合成正例）；异常路径在 E2/E3 均返回 rc=0 并给出 `partial`/`failed` 结论 |
| missing | 真实案例图稿与内容不在公开数据内（见 §5.1） |
| 复现 | 在 `submission/` 目录执行 `python3 scripts/selftest.py`，应得 `SUMMARY: 89 PASS / 0 FAIL` 与 `SELFTEST_RESULT: PASS` |

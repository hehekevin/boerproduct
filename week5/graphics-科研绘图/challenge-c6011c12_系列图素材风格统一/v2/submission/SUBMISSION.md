# SUBMISSION.md · 科研绘图｜G01 系列图的素材与风格统一

本包为 `series-figure-style-unify` v2 提交说明，按「好任务 / 好作品 / 好效果」三块撰写。文中所有验证结论均来自本包脚本的真实运行，未使用或编造任何平台基准分数。

## 好任务

**面向什么任务。** 本题面向「同一论文或研究汇报中的多张系列科研图稿」的统一与复用：一组已有或待增补的 SVG 图稿，各自字体、字号、线宽、配色与对象画法不一致；同时给定参考样式（`style.json`）、可用素材（`assets_map.json` + 素材 SVG）与术语统一表（`terms.csv`）。期望产出是：视觉规则统一的系列图稿（可编辑 SVG + PNG 预览）、可继续复用的样式配置与素材对应关系，以及满足案例 `output_contract` 的 `/app/output/result.json`。

**典型输入与期望产出。** 输入为 `/input/case.json`、`task.md` 及同目录/子目录下的图稿、样式、素材映射、术语表（图稿数量、是否含素材替换或术语替换随案例变化）。期望产出为：每张图统一后的 SVG 与 PNG 预览；可复用的 `style_config.json`、`asset_mapping.json`；说明守恒、统一性与异常情况的 `compliance_checks` 与 `exceptions`。

**明确不处理的情况。** 不生成新的科学内容、数据、坐标或图例，不做位图级重绘，不调用外部生图模型或渲染器，不虚构检查结果；对无法解析的图稿按原样保留并如实报错。

**为什么值得做。** 系列图的一致性（对象画法、图标、配色、字体）与科学内容的准确保留，是科研图稿评审与后续增补替换中最常见的返工点。把这套规则固化为可复用 Skill，新增或替换一张图时只需沿用已确认的配置即可继续保持统一，且每一步都可机器复核。

## 好作品

**包结构与分工。**

| 文件 | 职责 |
|---|---|
| `SKILL.md` | 入口：YAML frontmatter（name/description）、定位脚本目录的验证式写法、五步流程命令、判断规则、复用方式、硬约束与限制 |
| `scripts/case_probe.py` | Step 0：发现输入文件、宽容解析 `output_contract`、区分系列图与素材、先落一份合法的 `result.json` 骨架（保命） |
| `scripts/style_engine.py` | 核心引擎：`build`（样式配置）、`apply`（统一属性/素材替换/术语替换 + PNG 预览）、`check`（机检）、`result`（契约双写）、`run`（一步五步）、`preview`（单图预览） |
| `scripts/selftest.py` | 黑盒端到端自检：9 组合成场景、89 项断言 |
| `config.json` | 兜底配置：默认字体族、角色字号与线宽阶梯、兜底色板、预览参数、预算 |
| `references/rules.md` | 规则与字段参考（输入发现、契约解析、样式优先级、素材占位匹配、术语表别名、守恒与判定、`result.json` 结构、失败处理） |
| `examples/` | 合成示意输入与真实运行产物（仅文本，已注明不是正式答案） |

**主要步骤与判断规则。** ①侦察并落骨架 → ②按 `style.json` 优先、`config.json` 兜底、无样式时按图稿颜色分布派生，生成样式配置 → ③逐图改视觉属性：颜色按 CIELAB 最近色归并到调色板（近白归背景色），字体统一为单一字体族，字号与线宽就近吸附到阶梯，内联样式与 `<style>` CSS 同步处理；按 `assets_map` 以 `id/data-object/class/标签文本` 定位占位并等比缩放替换素材，保留占位 `id` 与文字；按 `terms.csv`（逗号/分号/制表符、BOM、`scope` 支持 `all`/`case_id`/文件名）替换标签用词，纯「术语+释义」两列只作参考不改写；④机检守恒（id、文字、元素数）与统一性（颜色无泄漏、字体/字号/线宽在阶梯内、PNG 合法），给出 `PASS/WARN`；⑤合成 `result.json`，契约字段同时写顶层与 `result` 子对象，未知契约字段按语义映射。全流程纯 Python 3 标准库、确定性、不联网，退出码恒 0，任何异常写入 `exceptions/uncertainties` 而不中断交付。

**如何调用并复用。** 运行时只需按 `SKILL.md` 定位脚本目录后执行 `python3 "$SK/scripts/style_engine.py" run --input /input --out /app/output --work /app/work --defaults "$SK/config.json"`（或按五步分步执行）。新增或替换图稿时沿用已确认的 `style_config.json` 与 `asset_mapping.json` 的 `object_to_asset`，把新图放进输入目录重跑即可自动沿用同一素材与样式规则。

## 好效果

**实际做过的验证。**

1. **合成端到端自检**：运行 `python3 scripts/selftest.py`，9 组场景（两图标准契约、三图嵌套样式、素材替换+术语替换、逗号 CSV 作用域、术语表模式、无样式默认派生、坏 SVG 降级、未知契约字段与空/不存在目录及错参、probe→build→apply→check→result 分步链路）共 **89 项断言全部通过**（`SUMMARY: 89 PASS / 0 FAIL`、`SELFTEST_RESULT: PASS`），覆盖：统一后颜色全部落入调色板、字体族唯一、字号/线宽在阶梯内、无素材替换时 id/文字/元素严格守恒、素材替换后占位 id 与文字保留且素材按包围盒缩放、术语替换和数值保留、PNG 预览合法且非空白、异常路径仍产出合法 `result.json`。
2. **合成示意案例实际运行**：`examples/example-input` 经引擎运行得到 `examples/example-output`（`verdict=PASS`、`status=success`，2 张 SVG + PNG、`style_config.json`、`asset_mapping.json`、`style_check.json`、`result.json`），其文本产物随包提供以便核对。
3. **素材与术语两侧的覆盖**：4 个公开输入清单显示案例包含 2 图/3 图、素材映射（3 个素材 SVG）与 `terms.csv` 等变化，引擎与自检分别针对这些变化建模验证；公开材料未提供真实图稿本体，未对真实测试案例结果作任何推断或声明。

**仍会失败或有限制的情况。** ①PNG 预览由内置软件光栅化器生成，忽略 `image`、滤镜与 `clipPath`，非 ASCII 字形（如中文）以实心块示意，精确文字以可编辑 SVG 为准（`result.json.uncertainties` 记录数量）；②素材替换依赖可识别的对象标识，无任何标识时保留原占位并在 `notes` 记 `asset_not_used`；③图稿为位图（非 SVG）或需要新绘制科学内容时不在本 Skill 能力范围；④若案例的 `style.json`/`terms.csv` 采用未覆盖的非常规结构，引擎会走兜底/术语表只读路径并在报告中记录，不会臆造。

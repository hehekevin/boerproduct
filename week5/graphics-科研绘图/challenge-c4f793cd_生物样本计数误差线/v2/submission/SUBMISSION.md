# 好任务
**面向的任务**：生物实验样本计数与误差线作图——给定原始长表 `raw.csv` 与实验设计 `design.json`，产出可直接投稿的组间比较图（个体散点 + 均值 + 误差线）。
- 输入：`raw.csv`（分组列、独立生物学个体列、可选技术重复列、测量值列；可带 BOM、缺值 `NA`/空/nan、科学计数法、表外组、组名尾随空白）与 `design.json`（`groups` 固定顺序、`paired`、`error_bar` SD/SEM/CI95、`scale` linear/log、`y_label`、`unit_name`、`width_cm`）。
- 产出：`figure.svg`（`svg.fonttype='none'`，gid `pts-*`/`mean-*`/`err-*`/`pair-*`）、600 dpi `figure.png`、英文 `caption.txt`。
- 不处理：箱线图、显著性检验、`design.json` 之外的图形类型；非正值在 log 口径下丢弃而不补造。
- 价值：独立生物学个体与技术重复混算、配对缺失个体不剔除、log 口径直接对原值求误差，是这类图最常见的三类统计错误；把口径写成确定性脚本可复核、可复用。

# 好作品
单一脚本 `make_plot.py` + 入口 `SKILL.md`：评测器直接执行 `python -X utf8 make_plot.py <raw.csv> <design.json> <输出目录>`，不依赖 AI 现写代码。
- **解析**：`utf-8-sig` 读入，列名精确/去空白/大小写不敏感三级匹配；组名 `strip()`，表外组剔除；缺值（空/`NA`/`nan`）行跳过。
- **统计**：先按 `(group, unit)` 聚合技术重复到个体；`paired=true` 取目标组 unit 交集整体剔除；linear 算术均值，log 先 log10 聚合与计算再换回（geometric mean）；SD（ddof=1）/SEM/CI95（t 分布 df=n−1，优先 `scipy.stats.t.ppf`，缺 scipy 回退内置 t 表）；log 口径误差线在 log 空间算、换回后上下不对称。
- **排版**：Arial 回退链（Arial 在首位）、全文字 7 pt（6–8 内）、`svg.fonttype='none'`；按组数自动定宽高（宽度 = `width_cm`，高度自适应但 ≤8 cm）；长组名按词换行，仍放不下自动 30/45/60/90° 旋转并加高画布；每组上方 `n = <整数>`；每组的个体散点、均值短横线、误差竖线分别设 `gid`（`pts-i`/`mean-i`/`err-i`），配对时逐个体 `pair-<unit>` 连线。
- **caption**：英文模板按 design 字段拼装：中心度量（log 明写 `geometric mean`）、唯一误差线类型（另两者不出现）、点与 n 代表 `unit_name` 个体并列出各组 n、技术重复聚合或单次测量、配对连线与剔除规则。
- **可靠性**：退出码恒 0；任何异常写占位 `figure.svg`/`figure.png`/`caption.txt`（含失败原因），不静默退出；零外部依赖（仅 matplotlib/numpy/scipy 可选）。

# 好效果
本地验证（2026-12-24，Windows + Python 3.11 + matplotlib 3.11.2 / numpy 2.4.6 / scipy 1.17.1）：
- **公开示例**（`examples/input/`，1231 B `raw.csv` + 320 B `design.json`）：`figure.svg` 235.28 × 169.51 pt（8.3 × 5.98 cm），gid `pts-1..3`/`mean-1..3`/`err-1..3` 齐全，全部文字 7 pt，`n = 6` × 3；`caption.txt` 332 B，含 `mean ± SEM`、`mice`、`technical replicates`、`unpaired`，不含 `SD`/`95% CI` 字样的歧义类型。
- **合成边界用例 3 组**（均通过独立校验脚本，逐项断言）：
  1. 配对 + log 口径 + CI95 + `technical=null`：含 `NA`/`nan`/空行、科学计数法、表外组、缺组个体；`pair-*` 5 条（共有个体），log10 上 `10^(mean ± t(0.975,4)·sd/√5)` 与手算一致；caption 含 `geometric mean`、`95% CI`，不含 ` SD `/` SEM `；字号 7 pt。
  2. 非配对 + 线性 SD + 技术重复 + 6 组长名 + `width_cm=5.5` + BOM + 组名尾随空格：无 `pair-*`；n=3 × 6；个体均值与 SD(ddof=1) 与手算一致；长组名按词换行，字号保持 7 pt。
  3. 线性 SEM + 技术重复 + 2 组 + `width_cm=17.1`：n=2/1，SEM 与手算一致，caption 只出现 `SEM`。
- 校验脚本输出：`ALL C4F TESTS PASSED`；`py_compile` 通过；脚本仅标准库 + 科学栈，无网络访问。

## 限制
1. 仅支持 `design.json` 描述的个体散点 + 均值 + 误差线图形；不画箱线图、不做统计检验。
2. log 口径丢弃非正值，不在图中标注被丢弃行数。
3. 缺组个体仅在 `paired=true` 时整体剔除；非配对时按组内可用值统计（n 随组不同）。
4. 评测环境若缺 Arial 由回退链渲染（SVG 字体族仍以 Arial 开头）。
5. 未在平台评测环境运行，以上均为本地验证结果。

# 好任务
**面向的任务**：电池充放电与循环性能作图——从不同测试仪导出的原始长表 CSV 与要求 JSON，画出选定圈的充放电曲线（比容量–电压）以及整段循环的容量保持率、库仑效率。
- 输入：CSV（列名/列序/单位/容量记录方式/工步列有无/静置位置/起止半圈/缺圈均可变，总圈数 3–500、行数可到几万）与 JSON（`active_mass` 及单位、`cycles`、`retention_base_cycle`、`retention_of`、`coulombic_efficiency`、`width_cm`）。
- 产出：`figure.svg`（`svg.fonttype='none'`；gid `chg-n`/`dchg-n`/`cyclabel-n`/`retention`/`ce`），可选 `figure.png` 预览。
- 不处理：测试仪私有二进制原始格式；不做 `dQ/dV`、倍率、EIS 等其它图型；不补造缺失测量。
- 价值：真实数据里“哪段是充电/放电、容量每工步归零还是每圈累计、CC 与 CV 怎么拼、缺圈缺半圈怎么不画错点”是这张图最常见的错误来源；把它们固化为确定性脚本后同一份数据每次出图口径一致、可核查。

# 好作品
单一脚本 `plot_cycles.py` + 入口 `SKILL.md`：评测器直接执行 `python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>`，不依赖 AI 现写代码；仅用 numpy / pandas / matplotlib。
- **列与单位识别**：圈号列别名归一化匹配（`Cycle ID`/`Cycle_Index`/`cycle number`/`Cycle`/`循环号`/`圈号`，排除 efficiency/retention 等干扰列）；工步列精确别名 + 模糊匹配，缺失时按电流符号；电压/容量单位从列名 `()`、`/`、`[]` 中提取（`Ah`/`mAh`/`mA.h`/`uAh`、`mV`/`V`）并换算。
- **工步判别**：先静置（`rest/pause/ocv/静置`），再放电（`dchg/discharg/放电`），再充电（`chg/charg/充电`），未知标签回退电流符号；静置行在任何计算前剔除。
- **容量形态**：单列（每工步从 0 重计）在「步标签变化」或「容量回落（>2% run_max）」处分段累加拼成一条连续曲线；双列（每圈清零、同圈累计）按充电行/放电行分别取列；首点容量 >0 时自动补 `(0, y0)` 使每半圈从 0 比容量起。
- **指标**：保持率按 `retention_of`（charge/discharge）与 `retention_base_cycle`（缺失时回退首个有值圈）；库仑效率按 `coulombic_efficiency` 分子/分母；缺半圈不画 CE 点也不画该半圈的保持率点；`cycles` 中不存在或有记录但无有效容量的圈不画不标。
- **渲染**：两面板（充放电曲线 + 循环性能双纵轴）；`svg.fonttype='none'`、Arial 回退链；刻度/图例 6 pt、轴标签 6.8 pt（均在 5–7）；图宽严格 `width_cm`（8.3/17.1）；10 色定性色板逐圈区分，同圈充电实线 `chg-n`、放电虚线 `dchg-n`；图例文字设 `cyclabel-n`（多列展开、不压线不重叠）；`retention`/`ce` 点集设 gid 并留足坐标边距。
- **可靠性**：退出码恒 0；异常写占位 `figure.svg`/`figure.png`；脚本同级 `示例出图/figure.svg` 为公开示例真实产物。

# 好效果
本地验证（2026-12-24，Windows + Python 3.11 + matplotlib 3.11.2 / numpy 2.4.6 / pandas 3.1.1）：
- **公开示例**（17,608 数据行、100 圈、列 `Record ID,Cycle ID,Step ID,Step Type,Time(s),Voltage(V),Current(mA),Capacity(mAh)`，请求 `cycles=[1,2,5,10,50,100]`）：约 3 s 产出 `figure.svg` 235.28 × 300.47 pt（8.3 × 10.60 cm，69,675 B）；gid `chg-*`/`dchg-*` × 6、`cyclabel-*` × 6（图例文本 1/2/5/10/50/100）、`retention` 100 点、`ce` 100 点；字号 6 / 6.8；第 1 圈充电 224.0 mAh g⁻¹（0.7325 mAh / 3.27 mg）、放电 196.0 mAh g⁻¹，第 100 圈充电 175.9、放电 175.5；保持率 100 圈 89.56%，库仑效率首圈 87.49%、第 100 圈 99.81%；`示例出图/figure.svg` 即该次输出。
- **合成边界用例 5 组**（独立校验脚本逐项断言，全部通过，输出 `ALL C85 TESTS PASSED`；每组 2.4–3.1 s）：
  1. `CC_Chg`+`CV_Chg` 拼接 + 静置段（静置刻意给异常电压验证被剔除）+ 缺圈 5/10 + 第 1 圈仅放电 + 第 3 圈仅充电：请求 `[1,2,5,10]` 只画 1、2；充电曲线 0→125.0 mAh g⁻¹ 连续单调（CC 0→100 与 CV 100→125 在 100 处衔接）；无 `chg-5`/`dchg-5`/`cyclabel-5` 残留；保持率 4 点（圈 1/2/4/6，值 100/80/78.33/76.67）、CE 3 点（圈 2/4/6，值 96/95.92/95.83）。
  2. 充/放双容量列 + 中文工步（`恒流充电/恒流放电/静置`）+ 列序打乱 + 温度列 + 圈号列 `循环号` + 单位 `mV/mA/Ah` + `width_cm=17.1` + `retention_of=charge` + `coulombic_efficiency=charge/discharge`：宽度 484.72 pt（17.1 cm）；Ah→mAh、mV→V 换算正确；保持率以第 2 圈为 100%（80/100/98）；CE 111.11 与 104.17（仅圈 1、2）；第 3 圈无放电 → 无 `dchg-3`、无 CE 点；静置行 4.8 V 未混入（曲线最大 4.2 V）。
  3. 无工步列、按电流符号判别（放电负、静置 0）、首圈先放后充、`Capacity /mAh` 单位写法、请求 9 个圈只存在 3 个：只画 1/2/3，无其余圈 gid 与标签；保持率/CE 手算值一致。
  4. 9 个请求圈全部存在（图例 2 行展开）：9 个 `chg`/`dchg`/`cyclabel` 齐全，9 条曲线颜色两两不同，全部文字不出画布、两两不重叠，字号 5–7。
  5. 500 圈 / 4000 行 / 9 请求圈 / 17.1 cm / `retention_base_cycle` 不存在：2.8 s 完成（限时 120 s）；保持率 500 点、CE 500 点；基准回退到第 1 圈（100%），第 500 圈 75.04%；CC+CV 拼接后最大比容量 239.92 mAh g⁻¹。
- 校验项：SVG 宽 = `width_cm`（±1.42 pt）；Arial 字体族首位；全部文字 5–7 pt、在画布内且两两不重叠；`cyclabel` 文本等于所画圈号；`retention`/`ce` 点数与独立 CSV 参考计算一致；`py_compile` 通过。

## 限制
1. 不解析测试仪私有二进制格式，输入须为符合题面变化范围的 CSV。
2. 只画充放电曲线 + 循环性能（保持率/库仑效率）两面板；不做 dQ/dV、倍率、EIS。
3. `retention_base_cycle` 在数据中不存在时回退到首个有值圈（题面未定义该情形，属实现约定）。
4. `figure.png` 为预览（本机 Arial 缺 `⁻` 上标字形时 PNG 中该字符显示为缺字框；SVG 保留 `mAh g⁻¹` 文本，评测按 SVG）。
5. 未在平台评测环境运行，以上均为本地验证结果。

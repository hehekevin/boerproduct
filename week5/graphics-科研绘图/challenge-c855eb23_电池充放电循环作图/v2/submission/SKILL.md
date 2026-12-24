---
name: battery-cycle-plot
description: 电池充放电与循环性能作图。读取电池测试记录 CSV（圈号/工步/电压/电流/容量列名与单位多变，容量可单列按工步归零或充放双列按圈累计，工步列可缺失）与要求 JSON（活性物质量与单位、要画的圈、保持率基准圈与容量类型、库仑效率定义、图宽），识别充放电半圈、剔除静置、把恒流+恒压拼成从 0 比容量起的连续曲线、换算 mAh g⁻¹，按配置算容量保持率与库仑效率，输出 figure.svg（svg.fonttype=none，gid chg-n/dchg-n/cyclabel-n/retention/ce）。评测器直接运行 plot_cycles.py，不调用 AI 现写脚本。
---

# 电池充放电与循环性能作图（challenge-c855eb23 · v2）

输入 `<数据.csv>` + `<要求.json>`，输出目录写 **figure.svg**（另附 `figure.png` 预览，非必需）。

## 运行入口（平台评测器直接执行）

```sh
python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>
```

`plot_cycles.py` 位于提交包根目录；仅用标准库 + numpy / pandas / matplotlib（均为评测环境预装包）。
退出码**恒 0**；任何异常写出占位 `figure.svg`（文本 `figure unavailable: input error`）与 `figure.png`，不静默退出。
脚本同级目录附带 `示例出图/figure.svg`（用公开 `example.csv` + `example_request.json` 跑出的真实产物）。

定位脚本（验证式命中，禁止 `find | head -1`）：

```sh
SK=""
for d in "$PWD" "$(dirname "$0")" /app/submission /skills/battery-cycle-plot; do
  if [ -f "$d/plot_cycles.py" ] && [ -f "$d/SKILL.md" ]; then SK="$d"; break; fi
done
echo "SK=$SK"
```

## 输入：要求 JSON

```json
{"active_mass": 3.27, "active_mass_unit": "mg", "cycles": [1, 2, 5, 10, 50, 100],
 "retention_base_cycle": 1, "retention_of": "discharge",
 "coulombic_efficiency": "discharge/charge", "width_cm": 8.3}
```
- `active_mass` / `active_mass_unit`：`"mg"` 或 `"g"`；比容量 = 容量(mAh) / 活性物质量(g) → **mAh g⁻¹**。
- `cycles`：需画充放电曲线的圈号（数据中不存在的圈**跳过，不得残留标注**）。
- `retention_of`：`"discharge"` 或 `"charge"`；`retention_base_cycle`：100% 基准圈（数据里没有时取首个有值的圈）。
- `coulombic_efficiency`：`"discharge/charge"` 或 `"charge/discharge"`，分子在前。
- `width_cm`：`8.3` 或 `17.1`（成图宽度严格等于该值）。

## 输入：CSV 变化范围（逐条已实现）

- UTF-8（可带 BOM），逗号分隔，首行表头，列序不固定，可有多余列（温度等）。
- 圈号列：`Cycle ID` / `Cycle_Index` / `cycle number` / `Cycle` / `循环号` / `圈号` 等（归一化匹配，排除含 efficiency/retention 的列）。
- 工步列：`Step Type` / `工步状态` 等，取值 `CC_Chg / CV_Chg / CC_DChg / Rest`、`Charge / Discharge / Rest`、`恒流充电 / 恒流放电 / 静置`；**缺失时按电流符号判别**（<0 放电、>0 充电、≈0 静置）；有工步列时忽略电流正负（可能全正或放电为负）。
- 单位写在列名里：`(mAh)`、`/mAh`、`[Ah]`、`/mA.h`、`(mV)`、`(V)`、`(A)`、`(mA)`；容量 `Ah`→×1000、`uAh`→×0.001 换算为 mAh，电压 `mV`→×0.001 换算为 V。
- 容量两形态：**单列**（每个工步从 0 重新计）→ 同半圈内按步标签变化或容量回落分段，逐段累加拼成一条连续曲线；**充/放双列**（每圈清零、同圈累计）→ 充电行取充电容量列、放电行取放电容量列。
- 任意工步间可有静置（含开头开路静置）→ 静置行严格剔除；圈号从 1 起，可缺圈，可先充后放或先放后充，首圈可仅放电、末圈可仅充电。

## 计算规则

1. 同圈充电（CC_Chg + CV_Chg）拼成一条**从 0 比容量起**的连续曲线（首个容量 >0 时自动补 (0, y0)）；放电同理。
2. 比容量（mAh g⁻¹）= 累计容量(mAh) / 活性物质量(g)。
3. **容量保持率**：`该圈 retention_of 半圈容量 / 基准圈同半圈容量 × 100%`；该圈缺对应半圈 → 不画该点；基准圈缺失 → 取首个有值的圈。
4. **库仑效率**：按配置分子/分母取两半圈容量之比 ×100%；**须充、放两半圈都存在且 >0**才画点，缺半圈不画。
5. `cycles` 中数据不存在的圈：不画曲线、不画 `cyclabel`、不占位。

## 输出 figure.svg

- `plt.rcParams['svg.fonttype'] = 'none'`，字体 Arial 回退链（Arial 在首位），文字 5–7 pt（刻度/图例 6，轴标签 6.8）。
- 两张面板：
  - **充放电曲线**：横轴 `Specific capacity (mAh g⁻¹)`、纵轴 `Voltage (V)`，线性刻度；每个半圈一条 `Line2D`：充电实线 `gid=chg-<n>`，放电虚线 `gid=dchg-<n>`；每圈颜色互不相同（10 色定性色板），同圈充/放同色以实/虚线区分；图例按圈号着色 `gid=cyclabel-<n>`，多列展开、不压线不重叠。
  - **循环性能**：横轴 `Cycle number`，左纵轴 `Capacity retention (%)`（圆点 `gid=retention`），右纵轴 `Coulombic efficiency (%)`（方块 `gid=ce`）；所有有效点都落在坐标范围内。
- 轴标签写清物理量与单位（`mAh g⁻¹`、`V`、`Cycle number`、`Capacity retention (%)`、`Coulombic efficiency (%)`）。
- 所有文字在画布内且互不重叠。

## 判断规则（易错点）

- 工步文本判定顺序：先静置（rest/pause/ocv/静置），再放电（dchg/discharg/放电），再充电（chg/charg/充电）；未知标签回退电流符号。
- 单列容量“每个工步归零”不能只看数值回落，还要在步标签变化（如 `CC_Chg`→`CV_Chg`）处切段累加；同一步内容量持平不得误切。
- 双列容量下充电行/放电行分别只读各自列，勿把上一半圈残留值混入。
- 请求的圈不存在或只剩一个半圈时，图例与曲线不得出现该圈残留。

## 自检与复用

```sh
# 小规模演示输入（公开示例前 10 圈的子集，示意、非正式答案）
python3 plot_cycles.py examples/input/example_first10cycles.csv \
  examples/input/example_first10cycles_request.json /tmp/out
grep -o 'id="\(chg\|dchg\|cyclabel\|retention\|ce\)[^"]*"' /tmp/out/figure.svg | sort -u
```

自检要点：`chg-n`/`dchg-n` 每个请求且存在的半圈一条；`cyclabel-*` 文本等于所画圈号；`retention`/`ce` 点数等于有效圈数；SVG 宽 = `width_cm`；字号 5–7。

## 限制

- 不解析电池测试仪的私有二进制格式（新威/蓝电/Arbin/Biologic 导出需先为符合上述变化范围的 CSV）。
- 不补造缺失测量：缺圈、缺半圈、缺容量值只跳过不插值。
- 只画充放电曲线 + 循环性能两面板这一种版式；不做 dQ/dV、倍率、EIS 等其它图型。
- 不联网；`figure.png` 仅作预览，不作为必要输出。

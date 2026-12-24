# 电池充放电与循环性能作图（challenge-c855eb23 · v2）

给定电池测试记录 CSV 与要求 JSON，识别充放电工步、换算比容量（mAh g⁻¹）、按配置计算容量保持率与库仑效率，输出带完整 `gid` 的 `figure.svg`（及 `figure.png` 预览）。

## 文件

| 文件 | 作用 |
|---|---|
| `SKILL.md` | Skill 入口：调用方式、CSV 变体范围、计算口径、gid 规范、限制 |
| `plot_cycles.py` | 唯一脚本；评测器直接执行 `python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>` |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 |
| `示例出图/figure.svg` | 用公开 `example.csv` + `example_request.json` 跑出的真实产物（69,675 B，8.3 cm 宽） |
| `examples/input/` | 公开 `example_request.json` 与公开 `example.csv` 前 10 圈子集（`example_first10cycles.csv`，84 KB）+ 对应请求 |
| `examples/output/figure.svg` | 上述 10 圈子集的实际输出 |
| `examples/README.md` | 示例说明（示意，非正式答案） |
| `GITHUB_URL.txt` / `worklog.md` | 归档地址与开发留档 |

## 快速开始

```sh
python3 plot_cycles.py examples/input/example_first10cycles.csv \
  examples/input/example_first10cycles_request.json /tmp/out
# /tmp/out/figure.svg 与 /tmp/out/figure.png
```

依赖：Python 3 + numpy / pandas / matplotlib。

## 处理口径（与题面 §6 契约一致）

1. **列与单位识别**：圈号列别名（`Cycle ID`/`Cycle_Index`/`cycle number`/`Cycle`/`循环号`/`圈号`…）；工步列可缺省（按电流符号：放电负、静置 0）；电压 `V`/`mV`、容量 `Ah`/`mAh`/`mA.h`/`uAh` 由列名括号/斜杠/方括号解析换算。
2. **工步**：`Rest/静置` 严格剔除；`CC_Chg`/`CV_Chg`（或 `Charge`、`恒流充电`）为充电半圈，`CC_DChg`/`Discharge`/`恒流放电` 为放电半圈。
3. **容量形态**：单列（每工步从 0 重计）在步标签变化或容量回落处分段累加；双列（每圈清零、同圈累计）按充电行/放电行取各自列。
4. **曲线**：同半圈各步拼成从 0 比容量起的连续曲线；比容量 = mAh / 活性物质量(g)。
5. **指标**：保持率按 `retention_of` 与 `retention_base_cycle`；库仑效率按 `coulombic_efficiency` 分子/分母；缺圈或半圈缺失不画对应 CE/保持率点；`cycles` 中不存在的圈不画不标。
6. **渲染**：`svg.fonttype='none'`；Arial 回退链；文字 5–7 pt；宽度严格 = `width_cm`；`chg-n` 实线、`dchg-n` 虚线、`cyclabel-n` 图例文字、`retention` / `ce` 点集；10 色定性色板逐圈区分。
7. 退出码恒 0；异常写占位 SVG/PNG。

## 版本说明

- v1（0 分）：纯标准库、无 `gid`、PNG 占位、未按契约解析多样 CSV 与指标口径。
- v2：按 §6 契约用 numpy/pandas/matplotlib 重写；列名/单位/单双容量/缺工步列/先放后充/缺圈缺半圈全部实现并经本地用例验证；gid 全量。

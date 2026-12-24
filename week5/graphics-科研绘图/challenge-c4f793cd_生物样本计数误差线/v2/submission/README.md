# 生物实验样本计数与误差线（challenge-c4f793cd · v2）

给定实验原始长表 `raw.csv` 与设计 `design.json`，按设计口径聚合技术重复、处理配对缺失、计算中心度量与误差线，产出可编辑 `figure.svg`、600 dpi `figure.png` 与英文 `caption.txt`。

## 文件

| 文件 | 作用 |
|---|---|
| `SKILL.md` | Skill 入口：调用方式、输入契约、计算规则、gid 规范、caption 要求、限制 |
| `make_plot.py` | 唯一脚本；平台评测器直接执行 `python -X utf8 make_plot.py <raw.csv> <design.json> <输出目录>` |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 |
| `examples/input/` | 公开示例输入文本（`raw.csv`、`design.json`） |
| `examples/output/` | 用本脚本跑上述输入得到的真实产物（`figure.svg`、`caption.txt`；PNG 为二进制未入包） |
| `examples/README.md` | 示例说明（示意，非正式答案） |
| `GITHUB_URL.txt` / `worklog.md` | 归档地址与开发留档 |

## 快速开始

```sh
python3 make_plot.py examples/input/raw.csv examples/input/design.json /tmp/out
ls /tmp/out   # caption.txt  figure.png  figure.svg
```

依赖：Python 3 + matplotlib / numpy（scipy 仅用于 t 分位数，缺失时自动回退内置 t 表）。

## 处理口径（与题面 §6 契约一致）

1. 组顺序固定为 `groups`，表外组剔除；组名两端 `strip()`。
2. `technical` 非空：先按 `(group, unit)` 求技术重复均值，再做统计；`null`：每个个体单次测量。
3. `paired=true`：取目标组 unit 交集（缺任一组即整体剔除），并为每个个体画一条 `pair-<unit>` 连线。
4. `scale=linear`：算术均值；`scale=log`：log10 均值再换回（geometric mean），误差线在 log10 上计算后换回，纵轴对数刻度。
5. 误差线：`SD`（ddof=1）/ `SEM`（SD/√n）/ `CI95`（t 分布，df=n−1）。
6. 每组上方标 `n = <整数>`；文字 6–8 pt，Arial，全部 gid：`pts-*`、`mean-*`、`err-*`、`pair-*`（可选）。
7. `caption.txt` 为英文：写明中心度量、唯一误差线类型、点与 n 代表 `unit_name` 个体、技术重复聚合方式、配对连线与剔除规则。

## 版本说明

- v1（0 分）：纯标准库手写 SVG，无 `gid`、无对数/CI95 完整口径、PNG 为占位、字段自造。
- v2：按 §6 契约重写为 matplotlib 脚本；`svg.fonttype='none'` 保留文本；`gid` 全量设置；600 dpi PNG；英文图注全覆盖；失败也写出占位产物且退出码恒 0。

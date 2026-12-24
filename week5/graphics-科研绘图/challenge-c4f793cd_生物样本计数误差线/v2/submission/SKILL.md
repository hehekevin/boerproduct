---
name: bio-sample-count-errorbar
description: 生物实验样本计数与误差线作图。读取原始长表 raw.csv 与实验设计 design.json（分组顺序、独立生物学个体、技术重复、是否配对、误差线类型 SD/SEM/CI95、线性或对数口径、图宽），先把技术重复聚合到个体层级，配对设计剔除缺组个体，按口径计算中心度量与误差线，输出带 pts/mean/err/pair gid 的 figure.svg（svg.fonttype=none）、600 dpi figure.png 与英文 caption.txt。评测器直接运行 make_plot.py，不调用 AI 现写脚本。
---

# 生物实验样本计数与误差线（challenge-c4f793cd · v2）

输入 `raw.csv` + `design.json`，输出 **figure.svg + figure.png（600 dpi）+ caption.txt**。
核心：**技术重复不是独立样本**；配对设计缺组个体整体剔除；线性口径算术均值、对数口径几何均值；误差线类型严格按 `design.json`。

## 运行入口（平台评测器直接执行）

```sh
python -X utf8 make_plot.py <raw.csv> <design.json> <输出目录>
```

脚本 `make_plot.py` 位于提交包根目录，零外部依赖（仅标准库 + matplotlib/numpy/scipy，缺 scipy 时自动回退内置 t 表）。
退出码**恒 0**；任何异常都会写出占位 `figure.svg`/`figure.png` 与 `caption.txt`（写明失败原因），不静默退出。

定位脚本（验证式命中，禁止 `find | head -1`）：

```sh
SK=""
for d in "$PWD" "$(dirname "$0")" /app/submission /skills/bio-sample-count-errorbar; do
  if [ -f "$d/make_plot.py" ] && [ -f "$d/SKILL.md" ]; then SK="$d"; break; fi
done
echo "SK=$SK"
```

## 输入契约

`design.json`：
- `columns`：`group`（分组列）、`unit`（独立生物学个体列）、`technical`（技术重复列，无技术重复时为 `null`）、`value`（测量值列）。
- `groups`：作图组名及从左到右固定顺序；原始表中不在此列表的组**剔除**。
- `paired`：`true` 时缺少任一目标组数据的个体**整体剔除**（所有组都不画该个体）。
- `error_bar`：`"SD"`（ddof=1）/ `"SEM"`（SD/√n）/ `"CI95"`（t 分布，df=n−1）。
- `scale`：`"linear"`（算术均值，误差线 = center ± half）或 `"log"`（原始值先 log10，技术重复聚合、均值、误差都在 log10 上算，再 10^x 换回原单位，纵轴为对数刻度）。
- `y_label`、`unit_name`（n 对应的生物学单位英文复数）、`width_cm`（±0.05 cm，图高 ≤ 8 cm）。

`raw.csv`：UTF-8（可带 BOM）；组名两端空白 `strip()`；缺值空/`NA`/`nan` 跳过该测量；科学计数法按浮点解析；非配对个体编号仅组内唯一；配对个体编号跨组一致。

## 计算规则

1. **聚合到个体**：`technical` 非空时先求每个 `(group, unit)` 的技术重复均值；为空时每个个体只有单次测量。
2. **配对剔除**：`paired=true` 时取所有目标组共有 unit 的交集，再逐组统计。
3. **中心度量**：linear → 算术均值；log → log10 均值换回（geometric mean）。
4. **误差线**：SD = 个体值样本标准差（ddof=1）；SEM = SD/√n；CI95 = t(0.975, n−1)·SD/√n。
   log 口径下误差半宽在 log10 值上算，再按 `10^(center±half)` 换回（误差线上下不对称）。
5. **n**：每组参与统计的生物学个体数（整数），画在每组上方 `n = <整数>`。
6. `n = 0` 的组保留横轴位置、标注 `n = 0`，不画点与均值。

## 输出与 gid（评分器按 gid 量测）

| 元素 | gid | 说明 |
|---|---|---|
| 个体数据点 | `pts-<i>` | 每组一个 scatter 集合，i 从 1 按 `groups` 顺序 |
| 均值/几何均值 | `mean-<i>` | 每组的短横线（Line2D） |
| 误差线 | `err-<i>` | 每组的竖向误差线（Line2D） |
| 配对连线 | `pair-<unit>` | 仅 `paired=true` 时，逐个个体一条 Line2D（unit 非字母数字转 `_`） |

- `plt.rcParams['svg.fonttype'] = 'none'`，字体 Arial（回退 Liberation Sans/DejaVu Sans，family 列表首位恒为 Arial）。
- 所有文字 6–8 pt，不出画布、互不重叠；组名过长时按词换行，仍放不下则自动 30/45/60/90° 旋转并加高画布。
- 非配对时**不画**任何 `pair-*` 连线。
- `figure.png` 以 600 dpi 保存。

## caption.txt（英文，必备信息）

- 中心度量：linear 写 `mean`；log 明确写 `geometric mean` 与 log10 处理。
- 误差线类型**唯一**：`SD` / `SEM` / `95% CI` 三选一（另外两者不得出现）。
- 说明每个点与 n 代表一个生物学个体（含 `unit_name` 词汇），并列出各组 n。
- `columns.technical` 非空 → 写明每个点为 technical replicates 的聚合结果；为空 → 写明单次测量。
- `paired=true` → 写明连线语义与缺失个体剔除规则；`false` → 写明无连线。

## 判断规则（易错点）

- 组名比较前 `strip()`；表外组一律剔除（即使有数据）。
- 个体编号只保证组内唯一：非配对时跨组同编号不得合并。
- log 口径先过滤非正值；误差线在 log 空间算，绝不直接对原值求 SD。
- 缺值/非数值行跳过但不补造；整个个体缺测时按配对规则处理。

## 复用与自检

```sh
# 最小调用（examples 为公开示例的文本副本，示意、非正式答案）
python3 make_plot.py examples/input/raw.csv examples/input/design.json /tmp/out
# 产物：/tmp/out/figure.svg、/tmp/out/figure.png、/tmp/out/caption.txt
grep -o 'id="[a-z]*-[^"]*"' /tmp/out/figure.svg | sort -u
```

自检要点：`pts-*`/`mean-*`/`err-*` 数量 = 组数；`pair-*` 仅在 paired=true 时出现；字号全部 6–8；caption 只含一种误差线名称。

## 限制

- 只支持 `design.json` 描述的 2–6 组、个体点 + 均值 + 误差线这一种图形；不画箱线图、不做显著性检验。
- `log` 口径要求原始值 > 0；非正值会被丢弃并在 caption 不体现（不补造）。
- 字体缺失 Arial 时按回退链渲染，SVG 中字体族仍以 Arial 开头。
- 不读取题面以外的文件，不联网。

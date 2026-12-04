# 生物实验样本计数与误差线 Skill（S04）

按实验设计聚合技术重复→个体层级，计算均值与误差线，生成统计图与英文图注。

## 用途
区分独立样本与技术重复，按 design.json 规则聚合、处理配对、计算均值（线性=算术/对数=几何）与误差线，生成 figure.svg/png + caption.txt。

## 脚本调用（平台约定）
```bash
python3 make_plot.py <raw.csv> <design.json> <输出目录>
```

## 输入/输出
- 输入：raw.csv + design.json（组别/个体/技术重复/配对/误差线/口径）
- 输出：figure.svg + figure.png(600dpi) + caption.txt

## 脚本
- scripts/make_plot.py：技术重复聚合 + 配对剔除 + 均值/误差线（SD/SEM）+ 几何均值 + SVG 生成 + caption。

## 最小调用示例
```bash
python3 scripts/make_plot.py examples/raw.csv examples/design.json examples/out
```
examples/ 为合成示意（虚构），非正式答案。

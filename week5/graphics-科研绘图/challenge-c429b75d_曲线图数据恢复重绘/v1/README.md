# 曲线图片数据恢复与可编辑重绘 Skill（S05）

从曲线图片恢复可辨认数据，重绘为可编辑矢量图。

## 用途
按 meta.json 做像素→数值标定（含对数轴），区分系列，提取数据写 data.csv，重绘可编辑 figure.svg（真实矢量）。

## 脚本调用（平台约定）
```bash
python3 digitize.py <图片> <meta.json> <输出目录>
```

## 输入/输出
- 输入：PNG/JPG + meta.json（坐标刻度/轴类型/系列名/颜色）
- 输出：data.csv（表头 series,x,y）+ figure.svg（可编辑矢量）

## 脚本
- scripts/digitize.py：标定 + 像素→数值 + 系列区分 + data.csv + SVG 矢量重绘。

## 最小调用示例
```bash
python3 scripts/digitize.py examples/curve.png examples/meta.json examples/out
```
examples/ 为合成示意（虚构），非正式答案。

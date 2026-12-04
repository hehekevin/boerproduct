# 荧光显微组图与比例尺 Skill（S03）

多通道荧光显微组图 + 按物理像素尺寸计算比例尺。

## 用途
读 16 位灰度 TIFF + OME-XML/JSON 元数据，核对样品/通道，统一显示范围，伪彩合成 Merge，按物理像素尺寸算比例尺，生成 figure.svg/pdf/png + figure_info.json。

## 脚本调用（平台约定）
```bash
python3 make_figure.py <输入目录> <输出目录>
```

## 输入/输出
- 输入：figure.json + *.tif + 元数据（物理像素尺寸/位深/通道）
- 输出：figure.svg + figure.pdf + figure.png(300dpi) + figure_info.json

## 脚本
- scripts/make_figure.py：元数据解析 + 比例尺计算 + 组图 SVG 生成。

## 最小调用示例
```bash
python3 scripts/make_figure.py examples/in examples/out
```
examples/ 为合成示意（虚构），非正式答案。

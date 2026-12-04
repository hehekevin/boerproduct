# 规范导出与文件检查 Skill（S06）

按给定规范导出科研图稿，逐项检查真实文件属性，写 preflight.json。

## 用途
调用作图脚本 make_figure()，按配置导出 TIFF/PDF/EPS，实测文件属性（格式/尺寸/分辨率/颜色模式/压缩/线宽/大小），写 preflight.json（required/measured/pass/all_pass）。

## 脚本调用（平台约定）
```bash
python3 export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

## 输入/输出
- 输入：要求.json + 作图脚本.py（make_figure()）
- 输出：导出文件 + preflight.json

## 脚本
- scripts/export_artwork.py：加载 make_figure + 按配置导出 + 实测文件属性 + preflight.json。

## 最小调用示例
```bash
python3 scripts/export_artwork.py examples/requirements.json examples/plot.py examples/out
```
examples/ 为合成示意（虚构），非正式答案。

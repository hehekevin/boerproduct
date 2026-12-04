# XRD 图稿自查与修复 Skill（S01）

对照 data.json 检查 XRD 双面板图稿的标注错误并只修错误，保留正确曲线与内容。

## 用途
指导 Agent 用 fix_figure.py 对照 data.json 找峰位标签/样品名/PDF卡片编号/图例颜色的错误，只修错误，严禁改实验曲线数据，并重导出与 SVG 一致的 PNG。

## 脚本调用（平台约定）
```bash
python3 fix_figure.py <图稿包目录> <输出目录>
```

## 输入/输出
- 输入：figure.svg + figure.png + data.json + tools/svg2png.py
- 输出：修复后 figure.svg + figure.png + issues.json

## 脚本
- scripts/fix_figure.py：对照 data.json 检查 + 修复 + path 守恒校验 + PNG 重导出。

## 最小调用示例
```bash
python3 scripts/fix_figure.py examples/pkg examples/out
```
examples/ 为合成示意（虚构），非正式答案。

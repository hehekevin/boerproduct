# 电池充放电与循环性能作图 Skill（S02）

从电池测试 CSV + JSON 配置生成准确的充放电与循环性能图。

## 用途
识别充放电工步、换算比容量、按配置计算循环/保持率/库仑效率、合理处理缺失数据，生成 figure.svg。

## 脚本调用（平台约定）
```bash
python3 plot_cycles.py <数据.csv> <要求.json> <输出目录>
```

## 输入/输出
- 输入：CSV（列名变体）+ 配置 JSON（活性物质量/单位/容量类型/库仑效率定义等）
- 输出：figure.svg + result.json

## 脚本
- scripts/plot_cycles.py：CSV 解析 + 列名变体识别 + 工步识别 + 单位换算 + 指标计算 + SVG 生成。

## 最小调用示例
```bash
python3 scripts/plot_cycles.py examples/data.csv examples/config.json examples/out
```
examples/ 为合成示意（虚构），非正式答案。

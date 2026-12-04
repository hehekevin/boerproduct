# XRD 图稿自查与修复 Skill（v3 全新方案）

Agent 是判断大脑，脚本是执行的手。

## 核心思路
- Agent 亲自读 data.json（对照基准）和 figure.svg（当前标注），用 XRD 知识判断哪里错了。
- fix_figure.py 只执行 Agent 已决定的精确替换（old→new），不猜 data.json 结构、不自行判断对错。

## 脚本调用（平台约定）
```bash
python3 fix_figure.py <图稿包目录> <输出目录> --fixes fixes.json
```
fixes.json 是 Agent 读完图稿后写的修复指令：
```json
{"text_fixes":[{"old":"25.5","new":"20.5"}],"color_fixes":[{"old":"#00ff00","new":"#ff0000"}]}
```

## 输入/输出
- 输入：图稿包（figure.svg + figure.png + data.json + tools/svg2png.py）
- 输出：修复后 figure.svg + figure.png + issues.json + result.json

## 脚本
- scripts/fix_figure.py：执行确定性替换 + svg2png 重导出 + path 守恒校验 + 写 issues/result。

## 最小调用示例
```bash
python3 scripts/fix_figure.py examples/pkg examples/out --fixes examples/fixes.json
```
examples/ 为合成示意（虚构），非正式答案。

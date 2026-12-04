# 语境判别：AI 特征是否构成编辑问题 Skill

判断脚本圈出的 AI 式候选是否真正构成编辑问题（应修改/应保留），不改写原文。

## 用途
把"命中了某种形式"与"应该修改"分开，保护承担定义/方法顺序/证据限定/结论边界的正常学术表达。

## 输入/输出
- 输入：Word（候选锚点）+ 脚本候选清单 + 编辑范围
- 输出：result.json（统一字段 + judgments）

## 脚本
- scripts/judge_check.py：候选全判 + decision 二选一 + 有依据校验。

## 最小调用示例
```bash
python3 scripts/judge_check.py --result examples/example-result.json --case examples/example-case.json
```
examples/ 为合成示意（虚构），非正式答案。

# 局部修改与连续版本保护 Skill（G03）

只修改科研插图中指定的对象，保护其余内容，连续多轮修改正确继承。

## 用途
把整图建模为命名对象图元组，逐轮只替换目标对象颜色/形状、其余保持原样，连续多轮按 base_version 正确衔接，全部可机械取证。

## 输入
- /input/case.json：原图 + rounds[]（每轮 base_version/target_object/modification/protected）+ 可选 objects[] + output_contract

## 输出
- /app/output/figure_rN.svg：各轮修改结果（矢量，可编辑）
- /app/output/result.json：含 edit_records + final_figure + before_after + compliance_checks

## 脚本
- scripts/local_edit.py：确定性对象重绘，逐轮只改目标对象
- scripts/audit_local_edit.py：图稿取证（保护守恒 / 目标命中 / 版本链 / 纯矢量）

## 最小调用示例
```bash
python3 scripts/local_edit.py --case examples/example-case.json --out /tmp/out
python3 scripts/audit_local_edit.py --case examples/example-case.json --out /tmp/out \
  --records /tmp/out/_edit_records.json --aux /tmp/audit.json
python3 selftest/selftest.py
```
examples/ 为合成示意（虚构），非正式答案。
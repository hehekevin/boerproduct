# 文字修正与中英双语排版 Skill（G04）

修正科研插图中的文字标签，按目标语言版本排版，保留非目标图形。

## 用途
把每个目标标签的 <text> 精确替换为输入的 correct_text，按 en/zh/bilingual 渲染，短标签换长标签或双语时自适应字号与换行、避免重叠。

## 输入
- /input/case.json：原图 + labels[]（label_id/correct_text/lang）+ target_language + output_contract

## 输出
- /app/output/figure.svg：修正文字后的图（矢量，可编辑）
- /app/output/result.json：含 labels + target_lang + change_note + compliance_checks

## 脚本
- scripts/label_fix.py：确定性文字替换 + 排版
- scripts/audit_label_fix.py：图稿取证（文字精确 / 语言版本 / 排版无重叠 / 纯矢量）

## 最小调用示例
```bash
python3 scripts/label_fix.py --case examples/example-case.json --out /tmp/out
python3 scripts/audit_label_fix.py --case examples/example-case.json --out /tmp/out \
  --records /tmp/out/_label_records.json --aux /tmp/audit.json
python3 selftest/selftest.py
```
examples/ 为合成示意（虚构），非正式答案。
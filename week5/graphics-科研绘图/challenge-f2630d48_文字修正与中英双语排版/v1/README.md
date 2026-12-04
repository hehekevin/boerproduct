# 文字修正与中英双语排版 Skill（G04）

修正科研图中的文字标签（错字/符号/单位），完成中英双语排版，保留非目标图形。

## 用途
指导 Agent 按输入的准确文本/中英对照表修正标签，处理短标签换长标签与中英双语的换行/字号/位置，避免遮挡。

## 输入
- /input/case.json：原图 + labels[]（准确替换文字）+ target_language + output_contract

## 输出
- /app/output/figure.png：更新文字后的图
- /app/output/result.json：含 labels + target_lang + 标签核对结果

## 脚本
- scripts/label_check.py：标签工单构建 + 文字准确/语言版本机械校验。

## 最小调用示例
```bash
python3 scripts/label_check.py build --case examples/example-case.json --out /tmp/labels.json
python3 scripts/label_check.py check --labels /tmp/labels.json --result examples/example-result.json --out /tmp/check.json
```
examples/ 为合成示意（虚构），非正式答案。

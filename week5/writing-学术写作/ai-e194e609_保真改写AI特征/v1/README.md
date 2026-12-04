# 保真改写：AI 特征如何改得更好 Skill

把编辑圈定的 AI 式表达改得更好，同时保真（事实/条件/引文/证据/力度）。

## 用途
逐段交付可直接替换的改写稿 + 保真核对表，只改编号圈定段落，保住科学含义。

## 输入/输出
- 输入：Word 稿（黄色高亮编号 E01-E08）+ 编辑要求
- 输出：result.json（统一字段 case_id/result/evidence/status/uncertainties）

## 脚本
- scripts/fidelity_check.py：编号段齐全 + 每段有改写稿与核对表 + 未改未编号段校验。

## 最小调用示例
```bash
python3 scripts/fidelity_check.py --result examples/example-result.json --case examples/example-case.json
```
examples/ 为合成示意（虚构），非正式答案。

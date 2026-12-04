# 专业领域中英术语库建设 Skill

积累、核验、维护中英术语库，每条术语可逐条回查到文献证据。

## 用途
从来源文献搜集候选术语，核对原文用法与中英概念对应，归并重复，产出正式术语表 + 待补证表 + 逐条证据。

## 输入/输出（七个文件）
- terms.json：正式术语表（稳定ID/中英文/子方向/定义/边界/别名/证据ID/状态）
- pending.json：待补证表（无法确认条目 + 原因）
- evidence.json：逐条证据（文献ID/短引文/位置/阅读范围/条目关联）
- sources.json：来源清单
- changes.json：修改记录（合并去向、前后值）
- run-log.json：运行记录（执行条件/原始输出/未完成）
- summary.md：摘要

## 核心纪律
- 每条收录术语必有证据；不编造不凑数。
- 状态如实：missing/unread/access_failed/concept_mismatch。
- 重复词形合并需理由；关键词出现≠确立定义。

## 脚本
- scripts/term_check.py：字段齐全 + 证据关联 + 状态枚举校验。

## 最小调用示例
```bash
python3 scripts/term_check.py --out-dir examples --out /tmp/term_check.json
```
examples/ 为合成示意（虚构），非正式答案。

# 第5期 中英术语库建设 开发记录

## 需求理解
- 任务：在申报领域内积累/核验/维护中英术语库，产出七个结构化文件。
- 三案例：C01审核旧表 / C02从文献建新表 / C03维护旧表（补证/修订/扩充）。
- 每条术语必带：稳定ID/中英文/子方向/定义/边界/别名/证据ID/状态。
- 状态四值：missing/unread/access_failed/concept_mismatch。
- 硬约束：不编造凑数、合并需理由、只离线材料。

## 设计
- SKILL 六步：建骨架→整理候选→读证据核对→输出正式表+待补证→检查关联→记录。
- term_check.py：字段齐全 + 证据关联 + 状态枚举。

## 交付
SKILL.md + term_check.py + README + worklog + example + GITHUB_URL。

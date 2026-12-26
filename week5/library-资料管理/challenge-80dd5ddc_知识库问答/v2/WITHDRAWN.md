# v2 已撤回（作废，勿作为基线）

- 题目：challenge-80dd5ddc · 知识库问答（library）
- v2 提交：attempt 181583，2026-12-25 21:16（北京），xingyao，glm-5.3-flash + workbuddy-agent
- v2 得分：46.6667（partial），低于提交前本队窗口最高 64.3333，亦低于 xingyao 的 v1 得分 61.0
- 撤回动作（2026-12-26，用户指令「选 2，先撤回 80dd5ddc 的 v2 影响」）：
  - `DELETE https://play.bohrium.com/api/attempts/181583` → `{"ok":true}`（HTTP 200）
  - 随后 `GET /api/attempts/181583` → HTTP 404 `{"error":"Not found"}`
  - `playground attempt list --challenge-id challenge-80dd5ddc` 与公开 `GET /api/attempts?challenge_id=challenge-80dd5ddc` 均已不含 181583
- 额度：提交时已扣（used=4/5，剩 1），删除 attempt 不返还额度
- 当前基线：回退到 **v1**（`v1/` 目录，xingyao 12-04，61.0）
- 备注：该题本队窗口最高为 64.3333（nailong 2026-12-07 attempt 150022，OpenClaw，包不在本工作区）；最后 1 次额度的基线选型待确认后再做小增量，v2 包仅留档不再使用

详细记录见工作区 `week5/build/challenge-80dd5ddc/v2/_meta/submission_log.md`「撤回 v2（2026-12-26）」。

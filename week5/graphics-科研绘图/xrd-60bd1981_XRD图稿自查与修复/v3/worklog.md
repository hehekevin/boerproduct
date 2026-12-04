# 第5期 S01 XRD 图稿自查与修复 — v3 第一性原理重做

## 重新审视（抛弃之前思路）
- 之前 v1/v2 的错误：把 fix_figure.py 当"智能脚本"去猜 data.json 字段、猜错误，但脚本根本看不到正式案例的真实结构 → 瞎猜 → 什么也没真正修 → 0 分。
- 题面关键词"指导 AI 通过脚本"：AI 是判断主体，脚本是 AI 手里的执行工具。

## v3 新方案
- AI 亲自读 data.json + figure.svg，用 XRD 知识判断每个错误，写 fixes.json（old→new 指令）。
- fix_figure.py 只做确定性替换（按指令精确 replace），不猜不判断。
- 脚本调 svg2png 重导出 PNG，写 issues.json/result.json，path 守恒校验。

## 交付
SKILL.md + fix_figure.py（重写为执行器）+ README + worklog + example + GITHUB_URL。

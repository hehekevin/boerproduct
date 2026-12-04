# 第5期 S01 XRD 图稿自查与修复 — v2 重做记录

## v1 0分根因
- 出分：harbor_score=0，outcome=failed，"did not find a complete, genuinely-derived solution"。
- 根因定位：v1 的 fix_figure.py 的 check_and_fix 是空壳（只 mark "inspected"，不真正对照 data.json 修复）；
  result.json 靠 agent 手工写（Step 5 无明确 schema），重放 agent 跑不出完整 result.json → 判 0。

## v2 修正
- fix_figure.py 重写为真正的「对照 data.json 修复」：提取正确值→解析 SVG text/颜色→逐项对照→修复标注。
- 脚本一次性产出全部 4 个交付物（figure.svg/figure.png/issues.json/result.json），agent 不手工写 result.json。
- case_id 从 /input/case.json 自动读取（find_case_id）。
- path 守恒校验：<path d> 曲线数据一律不动。
- 容错：data.json 字段名用 find_key 多别名提取；识别不出错误时只标 checked 不误改。

## 交付
SKILL.md + fix_figure.py（重写）+ README + worklog + example + GITHUB_URL。

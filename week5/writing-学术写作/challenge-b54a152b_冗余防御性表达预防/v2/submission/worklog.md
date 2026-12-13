# 第5期 讨论起草中的冗余防御性表达预防（b54a152b）v2 开发记录

## 需求理解
- 任务：从研究记录 + 来源状态明确的提纲，起草主张有据、边界清楚的讨论正文（起草预防，非事后删改）。
- T=0.4R+0.2V+0.4S；R 四维 40/30/20/10；C01—C03 三案等权各两遍 A/B；正文不附来源表/自评表。
- 输入契约：`/input/case.json` + `/input/materials/`（研究记录/提纲/文体范围），挂载 `/skills/weekly-skill`。
- 主产物 result.draft 完整可编辑正文；虚构关键证据/删除设计边界/违背忠实 → R 封顶 40。

## v1 → v2 增量（起点 54.33）
1. 新增 outline_triage.py：提纲来源状态识别引擎（fact/to_verify/future），起草时先把"待核实"与"事实"分开（v1 全靠模型现场判断，最容易混写）。
2. draft_check.py 增强：+空转套话黑名单（重要意义/值得深入探索/前景广阔）+无据缺陷防护（材料未报告的…缺陷）。
3. fidelity_check.py 改造成「草稿 vs 材料」核对：数值虚构防护 + 关键结果保留（原版比 changes 表，在起草场景是死代码）。
4. defensive_scan.py 加 `--result` 起草后兜底扫描模式（扫 result.draft 定位残留退让/受保护限定）。
5. build_skeleton.py + gain_probe.py（正常 vs 退化双跑 + 四类污染反例）。
6. 补 SUBMISSION.md（题面要求包根目录）。

## 来源
- 融合 grok/dafeiyu defensive_scan 规则表思路；outline_triage/draft_check/fidelity_check 为起草预防场景重写。

## 交付
SKILL.md + 6 脚本 + references/rules.md + README + SUBMISSION.md + worklog + examples + GITHUB_URL.txt。

## 自测
见 README 最小自检清单（4 条命令逐条 exit 0）；outline_triage 三态识别正确、draft_check 4/4 抓污染、fidelity 抓虚构/丢写、gain 双跑可复算。
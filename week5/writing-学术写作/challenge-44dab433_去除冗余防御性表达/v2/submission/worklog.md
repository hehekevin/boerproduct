# 第5期 去除冗余防御性表达（44dab433）v2 开发记录

## 需求理解
- 任务：清理讨论成稿中三类多余表达（无据疑虑/先立再否/空泛退让），保留五类必要限定。
- 评分 T=0.4R+0.2V+0.4S；R 四维 40/30/20/10。
- 输入契约：`/input/case.json` + `/input/materials/`（文本/JSON），非 .docx。
- 主产物 result.text 完整修订稿；重大错误（虚构证据/删边界/违背查实）R 封顶 40。

## v1 → v2 增量（起点 74.83，target 87.04）
1. 新增确定性定位引擎 defensive_scan.py：三类多余 + 五类必要的规则表逐句定位（v1 全靠模型现场判断）。
2. 新增 fidelity_check.py：original vs revised 七类要素核对，关键要素丢失判 fail（支撑 R3 20 分）。
3. build_skeleton.py：第 0 步落骨架 + 自动抽原稿纯文本。
4. clean_check.py 增强：+material_basis 非空 + 关键事实要素不丢失。
5. gain_probe.py：正常 vs 退化双跑 + 4 类污染反例。
6. 补 SUBMISSION.md（题面要求包根目录）。

## 来源
- 融合 grok/dafeiyu defensive_scan 规则表思路，修复 necessary 三元组解包 bug（命中即 ValueError），改通用文本输入。

## 交付
SKILL.md + 5 脚本 + references/rules.md + README + SUBMISSION.md + worklog + examples + GITHUB_URL.txt。

## 自测
见 README 最小自检清单（4 条命令逐条 exit 0）；defensive_scan 定位正确、fidelity 4/4 抓污染、gain 双跑可复算。
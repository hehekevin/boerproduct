# 第5期 保真改写AI特征（ai-e194e609）开发留档

## 历史提交（API 权威）
- v1：attempt 141610（2026-12-04 09:41:30Z，xingyao，workbuddy-agent + glm-5.3-flash）= 71.3333（outcome=partial，harbor_reward 0.7133，trace_factor 1.0）。
- 同题本队其他账号：149857（dafeiyu，harbor-lbg）= 70.0；150032（nailong，harbor-lbg）= 61.0。本队已用 3/5，剩 2 次。
- 全场参考：99 条已出分，均值 62.02，中位 62.0；最高 82.3333（153010，antigravity + gemini-4-neon）；≥75 仅 1 条。

## v1 的问题（对评分点）
- 无 SUBMISSION.md（题面第 4 节要求三块：好任务 / 好作品 / 好效果）。
- 无 M02 运行记录（公开开发材料运行记录：输入、配置、过程、结果、证据、缺失、状态）。
- 脚本不读 Word：fidelity_check.py 只查 result.json 结构，不读 docx、不看高亮/批注/编号/锁定段（S3 输入与复用失分）。
- 无保真机检规则：不查数字、单位、引文、否定、强度/对冲、条件、研究状态（R1/R2 与 V 稳定标记无保障）。
- SKILL 只有三句口号式手法，无 AI 特征诊断表、无示例、无公开案例检查清单。

## v2 决策（2026-12-20）
- 目标：补齐 M01/M02 与 S 设计证据，同时把 R3（表达）与 R1/R2（保真）做成“可机检 + 可复述”的流程，争取 V 组 B 臂稳定优于 A 臂。
- 不预置 C01–C03 答案、不写任何自造分数或未做过的检查；官方 P01 的 .docx 不在可下载公开数据集内（已核对 public-manifest 只含 5 个文本文件），M02 用自建合成样例并如实说明。
- 包内不发二进制：合成 .docx 由 selftest.py 在临时目录运行时生成。

## 实现
- scripts/docx_probe.py（v2.0）：zipfile + ElementTree 读 word/document.xml 与 word/comments.xml；抽段落、黄色高亮 spans、E01.. 编号段、批注并关联段落、表格、作者要求段、锁定提示（硬锁定/可原样保留软提示）；校验 material.sha256；`--auto` 逐级查找 input.json 与 docx；`--emit-skeleton` 生成 result.json 骨架（8 段原句已填）。
- scripts/fidelity_check.py（v2.0）：结构校验（统一字段/状态原因/case_id/缺段/越界/核对表覆盖/核对表三字段/原样保留须有理由/evidence 覆盖）+ 逐段机检（数字、统计量、单位、引文锚点、括号年份、否定极性、强度与对冲词、条件模式、计划 vs 完成状态、长度比、锁定段逐字）；输出 pass/review/fail 与逐条 code；`--emit-into` 回写 validator；退出码恒 0。
- scripts/selftest.py：运行时合成合成样例 X01_demo.docx（8 个黄色高亮编号段、1 条批注锁定 E06、1 张表、作者要求段、未编号只读段、中英混合），端到端正例 + 18 个负例 + 4 个异常项。
- SKILL.md（122 行）：硬约束/红线/预算 → 输入与脚本定位 → 五步流程（探测落骨架 → 只读诊断 → 逐段改写 → 机检定稿 → 交付呈现）→ 六类 AI 特征诊断表 → 手法库（合成示例）→ 保真六查 → result schema → 公开案例检查清单（C01/C02/C03/P01 题面公开信息）→ 异常降级 → 限制。
- references/rules.md：评分对齐、诊断表、手法库、保护点→机检代码映射、八条红线、公开案例清单。
- SUBMISSION.md：好任务 / 好作品 / 好效果 三块，映射 R1–R4、V1–V4、S1–S4 与 M01/M02，如实边界。
- RUN_RECORD.md：M02 运行记录（含命令、真实输出摘要、缺失说明、复现方法）。
- README.md：依赖安装、输入输出、快速上手、自检清单、FAQ、限制、失败处理、复用、版本来源。
- examples/：example-case.json、example-index.json、example-result.json（合成示意，非正式答案）。

## 本地实测
- selftest.py：SUMMARY: 29 PASS / 0 FAIL（正例链路 6 + 正例定稿 1 + 负例 18 + 异常 4）。
- 合成样例真实产物：probe stats paragraphs=11, tables=1, targets=8, comments=1, author_notes=1, locked_paragraphs=1；check verdict=pass targets=8 pass=8 review=0 fail=0。
- `--auto` 嵌套目录（cases/C01/input.json + materials/C01_demo.docx）自动发现命中，哈希不一致时给出 sha256_match=false 与 notes。
- 异构真实样式 .docx（5 段、E01–E03、1 段黄色高亮）探测正常退出并正确抽出。
- py_compile 通过；pre_submit_check 通过（提交前补跑并记录）。

## 待办
- 待用户确认后提交一次（预计 used 4/5，该题剩 1；合计 94→93）。
- 提交前 dry-run 核对 bundle 无 __pycache__/二进制；归档 boerproduct 并校验 GITHUB_URL 未登录可打开。
- 出分后回填 week5/ledger.json、第5期剩余额度清单.md、第5期12月赛期得分统计.md、_meta/submission_log.md。

# worklog — patent-search-verify v3（challenge-ad3e9357 专利与技术文献检索）

## 历史（v2，2026-12-08）
- v2 建立六脚本链：build_skeleton（骨架 + ledger 口径台账 + 候选正文保留）、extract_pdf（纯标准库 PDF 文本层提取）、
  topic_search（关键词/IPC-CPC/短语主题命中 + 逐字 tech_points）、norm_family（号码规范化 + 族键归并 + 确定性排序）、
  verify_check（7 项机械复算 + self_check/gates/unbacked_numbers/validator_verdict）、gain_probe（正常 vs 退化双跑 + 污染反例）。
- v2 本地实测示例链 7 项 PASS；历史提交 12-04 64.6667（141371）、12-08 62.3333（150344）。

## 2026-12-19 v3 重做记录
- 重读最新题面（w5redo/challenge-ad3e9357/task.md，107 行）：五方向（专利号/族、技术主题、法律状态、授权边界、风险分级）；判定三件事（只来自授权来源并标注库名/版本/查询日期；号码/同族/法律状态对得上官方登记；过程可复跑）；新增来源范围附注：有限 6 条专利记录 + 3 份 USPTO 传真 + 对比科学论文 + 号码/主题查询 + 来源定位的权利要求版本；当前官方法律状态未知；观测链接不是穷尽同族、也不代表权利要求范围相同；WO 合并 OCR 边界保留。
- 评估已有结果：v2 包 6 脚本结构完整、示例链可跑通 7 项 PASS；缺口：① 缺 SUBMISSION.md；② 未对"官方法律状态未知 / observed links 非穷尽同族 / OCR 合并边界 / 权利要求版本"设校验或显式字段；③ norm_family 的 family_groups[].scope 恒为 None，需模型手工回填，易漏。
- 策略：保留 v2 六脚本链，增补"来源范围诚实"层：新增字段 + 第 8 项校验 + norm_family 自动取 ledger 口径 + SKILL 新增边界章节 + 补 SUBMISSION.md。
- 改 verify_check.py：新增第 8 项 source_scope_honesty（始终开启，不随 ablate 关闭）：source_scope_note 必填；有 family_groups 时 family_scope_note 必填且每组 scope 非空；case 文本含 OCR 时 ocr_boundary_note 必填；keep 专利 legal_status 须有 lag_note；status 含 active/in force/granted/有效/授权有效/维持 等断言时须带快照/未知限定语，或 official_current=true 且 source boundary=green，否则 FAIL。
- 改 norm_family.py：新增 --work-dir 从 work/ledger.json 读 family_scope（simple/extended/observed_links，缺省 simple）；family_groups 写 scope 与 exhaustive:false；自动生成 family_scope_note。
- 改 SKILL.md：强制执行协议第 4 条补"不得无佐证声称当前有效"；新增「来源范围与诚实边界」章节（source_scope_note / legal_status 写法 / family_scope_note observed links / ocr_boundary_note / claim 版本写入 evidence.location）；schema 增三字段；校验器清单更新为 8 项；norm_family 命令加 --work-dir。
- 改 examples/example-result.json：补 source_scope_note / family_scope_note / ocr_boundary_note（示意）。
- 本地实测（示例 case）：build_skeleton → topic_search（hit P02/P04/P05/P06、miss P03）→ norm_family（4/6 号码归一、1 族 F-US16123456=P01,P02、6 条排序、scope=simple）→ verify_check 8 项全 PASS（source_scope_honesty 生效）；未填边界字段时该检查判 FAIL 并列出缺失项；gain_probe --emit-into --inject-pollution：正常 8 项检查 vs 退化 2 项（delta=6），污染副本正常模式 FAIL（6 条问题）。
- 新增 SUBMISSION.md（好任务/好作品/好效果，含 v2→v3 对照表与边界声明）；更新 GITHUB_URL.txt 到 v3。

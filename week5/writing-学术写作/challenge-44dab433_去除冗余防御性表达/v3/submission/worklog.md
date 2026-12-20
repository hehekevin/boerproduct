# 第5期 去除冗余防御性表达（challenge-44dab433）v3 开发记录

## 历史（前两次提交，平台出分）
- v1（attempt 141687，12-04，出分 74.83，outcome=partial）：纯模型主笔 + 最小 clean_check.py；SKILL 78 行。
- v2（attempt 150422，12-08，出分 66.75）：新增 build_skeleton / defensive_scan / fidelity_check / gain_probe，但实测复现了三个结构性缺陷（见下），分数反而降 8.08。

## 阶段 0–3 调研发现（决定 v3 重做而非打补丁）
- 真实输入结构：`/input/case.json` 的 `materials` 为 `["materials/evidence.md","materials/original.txt"]`；原稿是 `original.txt`，研究记录是 `evidence.md`，三案同构（C01/C02/C03）。
- 真实输出契约 output-contract v0.6：`{"case_id","result":{"text"},"evidence":[{"material_id","supports"}],"changes":[],"status":{"code","reason"},"uncertainties":[]}`；code ∈ success/partial/unable_to_determine/refused/failed；changes 在顶层、status 是对象、uncertainties 是数组。
- 题面口径：T=0.4R+0.2V+0.4S；不按否定词数、删除字数或与范文相似度计分；必要科学限定/阴性结果/忠实翻译/授权外保留文本不自动算多余设防；准确稿可保持。
- 复现 v2 缺陷：真实命名下 build_skeleton 输出 `draft_source=(merged texts)`、`draft_chars=320`，result.text 混入「# 研究记录」；defensive_scan 扫到 evidence.md（12 finding 里 9 条记录噪声，首条标题粘连）；v2 示例 result 为 status 字符串/uncertainties 对象/evidence(item,source)/changes 在 result 内。

## 方案 A：模型主笔 + 精准机械护栏 + 严格对齐真实契约（v3 = 本次）
- Step 0 重构 build_skeleton.py：按 case.json `materials` 清单解析角色（records/draft/req，original*/draft/manuscript/含稿→draft；evidence*/record*/research*/notes→records），`result.text` 只放原稿；写出 work/draft.txt、records.txt、requirements.txt、materials_manifest.json；无原稿时 status=no_draft_found，不拿记录冒充正文。
- Step 1 重构 defensive_scan.py（hedge_scan 3.0）：只扫原稿、段落感知分句（先剥标题/列表符）、三类冗余规则（A1–A4 / B1–B2 / C1–C5）+ 五类受保护 N1–N5、跨句「先立再否」配对 pairs、受保护锚词有记录支撑标 in_records；输出 findings/necessary/pairs 与 fix。
- Step 5 重写 fidelity_check.py（3.0）：D1 原稿数字不消失 / D2 不出现原稿+记录外数字 / D3 受保护锚词不消失 / D4 changes 的 original⊂原稿且非删除类 revised⊂修订稿 / D5 长度比（[0.55,1.6] 否则 review）。
- 新增 contract_guard.py（3.0）：校验并自动规范化到 output-contract v0.6（status 字符串→{code,reason}、uncertainties 对象→数组、evidence item/source→material_id/supports 且对齐 materials 清单、result.changes→顶层 changes、多余顶层键移出并报告 fixes）；--emit-into 写回；空稿不伪造正文（ok=false）。
- 重写 gain_probe.py（3.0）：normal 臂（defensive_scan 裁定只删 redundant 整句）vs blind 臂（否定词/弱化词启发式整句盲删）都走真实 fidelity_check 子进程；6 类污染反例（删数值/删设计边界/删引文/删比较对象/删阴性结果/虚构数字）+ 1 个未污染对照走真实子进程；9 条边界自测（空目录/缺 case/真实命名抽原稿/坏形状规范化/虚构数字/删阴性结果/删除类改动/原稿已合适无改动/rc 恒 0）。
- SKILL.md 82 行（≤150）：六步流程 + 删留判定表 + 真实契约 JSON + 五道核对表 + 校验器会抓的错 + 异常处置 + 已知限制 + 校验式脚本定位。
- 文档/示例同步：README（十项）、SUBMISSION（好任务/好作品/好效果三块 + 实测数字 + 诚实边界含 74.83/66.75/87.04）、references/rules.md（v3 规则表）、examples 改为真实形状（case.json 带 materials 清单、materials/evidence.md + original.txt、真实契约 example-result.json，均标示意非正式答案）、GITHUB_URL 指 v3。

## 本地实测（v3，真实子进程）
- 真实形状输入（_t/input/case.json + evidence.md + original.txt）：build_skeleton → `draft_source=original.txt`、`draft_chars=181`、`records_chars=135`、`result.text` 只含原稿（不含「# 研究记录」）；defensive_scan → `redundant=3 mixed=0 necessary=4 pairs=1`，记录 0 条进入 findings。
- 复杂样本（mixed + 英文段 + 小标题）：`mixed=1 necessary=2 neutral=1`，mixed 句 fix 写明「只改冗余部分（无据疑虑），保留同句必要限定（N1设计边界）」，小标题未与句子粘连。
- contract_guard 对坏形状 result（status 字符串/uncertainties 对象/item-source/result.changes/changelog）：9 fixes → verdict=fixed_with_warnings、ok=true；对骨架结果：移出 changelog + evidence 为空提示、ok=true。
- gain_probe --selftest（示例原稿）：verdict=pass；normal 删 3 句、误删受保护 0、fidelity=pass；blind 删 5 句、误删受保护 2、fidelity=fail[D3]；pollution 7/7 抓到（P1 D1、P2 D3、P3 D1+D3、P4 D3、P5 D3、P6 D2、C0 pass）；boundaries 9/9；verdict 修之前对照组误判 fail 已改（原稿加 2 句数据使正常清理长度比过线、对照只删 1 句冗余）。
- 示例六步自检全通过：①骨架 ok；②redundant=3 mixed=0 necessary=5 pairs=1；③fidelity pass 全部 5 项；④contract pass fixes=0；⑤gain verdict=pass boundaries 9/9。
- v2 旧示例喂 contract_guard：8 处 fixes + 6 条 material_id 不在清单 warnings（证明旧契约形状不合法）。
- 无 __pycache__/pyc 生成（脚本顶部 sys.dont_write_bytecode=True，子进程均以脚本为主体）。

## 待办（提交后）
- 预检 pre_submit_check → gen-trace → trace validate → 归档 boerproduct week5/writing-学术写作/challenge-44dab433_去除冗余防御性表达/v3 → push → GitHub 200 → dry-run → 用户确认后只提交一次 → 回写 ledger / 额度清单 / 得分统计 / submission_log / memory。

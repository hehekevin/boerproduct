# 第5期 保真改写AI特征（ai-e194e609）开发留档

## 历史提交（API 权威）
- v1：attempt 141610（2026-12-04 09:41:30Z，xingyao，workbuddy-agent + glm-5.3-flash）= 71.3333（outcome=partial，harbor_reward 0.7133，trace_factor 1.0）。
- 同题本队其他账号：149857（dafeiyu，harbor-lbg）= 70.0；150032（nailong，harbor-lbg）= 61.0。
- v2：attempt 173141（2026-12-20 14:07:06Z，xingyao，workbuddy-agent + glm-5.3-flash）= 69.6667（outcome=partial），低于 v1 的 71.3333。本队已用 4/5，剩 1 次。
- 全场参考：窗口内 100 条已出分，最高 82.3333（153010，antigravity + gemini-4-neon）；本队最佳 71.3333。

## v1 的问题（对评分点）
- 无 SUBMISSION.md（题面第 4 节要求三块：好任务 / 好作品 / 好效果）。
- 无 M02 运行记录（公开开发材料运行记录：输入、配置、过程、结果、证据、缺失、状态）。
- 脚本不读 Word：fidelity_check.py 只查 result.json 结构，不读 docx、不看高亮/批注/编号/锁定段（S3 输入与复用失分）。
- 无保真机检规则：不查数字、单位、引文、否定、强度/对冲、条件、研究状态（R1/R2 与 V 稳定标记无保障）。
- SKILL 只有三句口号式手法，无 AI 特征诊断表、无示例、无公开案例检查清单。

## v2 决策与实现（2026-12-20）
- 补齐 M01/M02 与 S 设计证据；docx_probe.py（v2.0）读 Word；fidelity_check.py（v2.0）结构校验 + 8 类逐段机检；references/rules.md；selftest.py 29 项；SKILL 122 行；SUBMISSION/RUN_RECORD/README。
- 结果：173141 = 69.6667，反低于 v1（71.3333）。

## v2 复盘（2026-12-22 前夜，实测三缺陷）
1. **选案静默**：`find_case_file` 按 `/input → /app/input → /app → cwd` 扫描取首个命中。多案例根目录 `--auto --case <根>` 静默选 C01（`notes=[]`、无警告）；cwd 测试因开发机 `D:\app\…\case.json` 先被扫到而报 `docx not found`。Harbor 内多案例目录同样会静默选错。
2. **编号前缀与 R4 冲突**：SKILL L44 曾推荐 rewrite 保留 `【E0X】` 前缀，examples/selftest 也带前缀；而 R4 明确「八段替换稿完整可直接粘贴」。
3. **激励过保守**：SKILL L41/L113「拿不准就保留得更接近原句」+ 大量 review 提示，压低改写力度，压 R3（表达 35 分）与 V1=ΔR3。

## v3 决策（2026-12-21，用户确认方案 A 七项）
1. `docx_probe.py` v3.0 新增 `--case-id C01|C02|C03|P01`；`resolve_case` 返回候选/`ambiguous`/`notes`，多候选或编号无匹配时明示，绝不静默；`_hint_case_id` 按 env（CASE_ID 等）→ cwd → 显式路径推断；`find_docx` 宽松搜索只在 sha256 或同名匹配时接受；骨架 `changelog` 记 `case_path` 与 `docx_sha256` 前 16 位。
2. `fidelity_check.py` v3.0 新增 `ID_PREFIX_RE`/`strip_id_prefix`：比对前剥离 `【E01】`/`[E01]`/`E01 `/`E01.` 等编号前缀，带前缀记 review `id_prefix_in_rewrite`；`kept_without_reason` 用去前缀文本；缺省 `--case` 时以 `index.case_path` 定位案例。
3. SKILL 激励翻转：硬约束 4「先保锚点，再动手改——每段至少 1 处可指出的改善；仅原句已清楚（如 C01 E01）才原样保留 + 理由」；硬约束 5「只写可粘贴正文，不带编号前缀」；Step 0 必须 `--case-id`；Step 4 默认由 index 定位案例。
4. SKILL §4 新增 1 个带数字/引文/对冲的高质量合成示范（80%、2 个样地、王伟等 2023、当…时、仅在、可能）。
5. SKILL 由 122 行压到 90 行（precheck 口径 `count("\n")+1`）。
6. 新增 `config.json`：默认语言/体裁/锁定范围/作者要求优先级/预算，被批注与输入文件覆盖。
7. 文档补执行模型与随机设置记录位、运行时输入 sha256 回写说明（RUN_RECORD §1/§3.1、SKILL Step 0/3/5）。

## v3 实现清单
- scripts/docx_probe.py（v3.0）：新增 `--case-id`、`resolve_case`（候选/`ambiguous`/`notes`）、`_hint_case_id`（env → cwd → 显式路径）；`find_docx` 只接受 sha256 或同名匹配；骨架 `changelog` 写 `case_path` 与 `docx_sha256` 前 16 位。
- scripts/fidelity_check.py（v3.0）：新增 `ID_PREFIX_RE`/`strip_id_prefix`（去 `【E0X】`/`E0X ` 前缀后再比对），带前缀记 review `id_prefix_in_rewrite`；缺省 `--case` 时以 `index.case_path` 定位案例。
- scripts/selftest.py（v3）：运行时合成两个 .docx（X01 八段+批注锁定+表格；P02 五段无锁定，同处多案例根目录），36 项：P0–P5、N0、N01–N18、PX1–PX2、S1–S5、E1–E4。
- SKILL.md（90 行，precheck 口径）：激励翻转为「先保锚点再动手改」、明确 `rewrite` 只写可粘贴正文、Step 0 必带 `--case-id`、新增带数字/引文/对冲的合成示范、Step 4 默认由 index 定位案例。
- config.json：默认语言/体裁/锁定范围/作者要求优先级/预算（`language=auto`、`only_numbered_targets=true`、`locked_paragraphs=preserve_verbatim`）。
- examples/：用 v3 脚本链重新生成 example-case/example-index/example-result（rewrite 无编号前缀、validator 3.0、check pass 8/8）。
- SUBMISSION.md / RUN_RECORD.md / README.md / references/rules.md（§8–§10）：同步 v3 改动、执行模型与随机设置记录位、运行时输入 sha256 回写说明、版本表补 v2=69.6667 与 v3。

## v3 本地实测
- selftest.py：SUMMARY: 36 PASS / 0 FAIL（P0–P5 6 + N0 1 + N01–N18 18 + PX1–PX2 2 + S1–S5 5 + E1–E4 4）。
- 合成样例真实产物已重生成（无前缀）：probe stats paragraphs=11, tables=1, targets=8, comments=1, author_notes=1, locked_paragraphs=1；check verdict=pass targets=8 pass=8 review=0 fail=0；validator.version=3.0。
- 示例校验：`--result examples/example-result.json --case examples/example-case.json --index examples/example-index.json` → pass 8/8。
- 异构真实样式 .docx（boerai/dafeiyu/w5-toolkit/sample.docx：5 段、E01–E03、1 段黄色高亮）探测复测正常（paragraphs=5, targets=3）。
- py_compile 通过；`trace.jsonl` 由 w5redo/gen_trace.py 生成，`trace validate` 报 `valid: true`、usable_events 全部可用。
- pre_submit_check：ok=true、errors=[]、14 文件、3 脚本、skill_lines=90；仅归档前 GITHUB_URL 第二行提示（归档 push 后正常）。
- 归档 boerproduct/week5/writing-学术写作/ai-e194e609_保真改写AI特征/v3/（submission 14 文件 + challenge.json + trace.jsonl），commit `e73e6cc`，push 成功，Unicode 链接未登录 curl tree=200、raw SKILL.md=200。
- dry-run：status=dry_run，14 artifacts（outputs/…），trace_steps 与 trace.jsonl 事件数一致，zip 无 `__pycache__`/`.pyc`/二进制。

## 提交记录（2026-12-22 14:18）
- 用户确认后提交一次：attempt **176149**（2026-12-22T06:18:26Z admitted，xingyao，workbuddy-agent + glm-5.3-flash）；回执 status=submitted、bundle sha256 9c24a5e9…、bytes 359,274、41 entries、job_id 146168；quota used=5/5、refused=false → 该题剩 0、合计 92。API 复核 status=submitted、scoringState.state=queued。
- 已回填 week5/ledger.json、第5期剩余额度清单.md、第5期12月赛期得分统计.md、_meta/submission_log.md。

## 出分（2026-12-23 12:32 查询）

attempt **176149**：score **62.3333**，outcome=partial，execStatus=completed，scoringDetails {gradable:true, harbor_reward:0.62333333, playground_score:62.333333, trace_factor:1.0}，summary "Received and graded in full. Solid — refine for a more complete and rigorous solution."；scoringState.state=final、scoreIsFinal=true。低于 v1 的 71.3333（本队最佳，v2 173141=69.6667），倒退 9.0；窗口最佳仍 71.3333（v1 141610）；天花板 82.3333；额度已用尽 5/5，无剩余机会。已回填 week5/ledger.json、第5期剩余额度清单.md、第5期12月赛期得分统计.md、ai-e194e609/_meta/submission_log.md。

## 待办
- 已出分 62.3333（低于 v1 71.3333 / v2 69.6667）；额度 5/5 用尽，该题收官（窗口最佳 71.3333 = v1 141610），无后续提交。

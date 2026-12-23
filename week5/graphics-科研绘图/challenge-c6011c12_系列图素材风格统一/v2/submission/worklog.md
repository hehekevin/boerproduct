# 第5期 系列图的素材与风格统一（challenge-c6011c12）开发留档

## 历史提交（API 权威）
- v1：attempt 141515（2026-12-04 16:55 提交，xingyao，workbuddy-agent + glm-5.3-flash）= 0.0（outcome=failed，harbor_reward 0.0；grading 摘要：did not find complete solution，重放未跑完）。本队已用 2/5（含 dafeiyu 149863），剩 3 次。
- 本队其他账号：dafeiyu 149863（2026-12-07 19:10，harbor-lbg）= 73.75（outcome=partial，Solid），为目前本队最高。
- 全场参考：窗口内最高 84.5（全时；163965），其后 84.25、83.0、82.5 等。

## v1 的问题（对评分点）
- 离线渲染依赖 cairosvg/rsvg/inkscape/chromium 回退链，Harbor 重放里容易整链失败 → 0 分（未找到完整解）。
- 风格统一靠模型逐图手改 + 手工写 `style_config`，图数多/结构复杂时预算内跑不完、结果不稳定。
- 无素材占位匹配与等比缩放替换、无术语表替换规则，`terms.csv`/`assets_map.json` 用途未落地。
- 无 `selftest.py`、无 `config.json`、无 `references/rules.md`、无 `SUBMISSION.md`；示例仅 1 个 JSON + 1 个 SVG。

## v2 决策与实现（2026-12-22，用户确认方案 A）
- 目标：把「靠模型逐图手改 + 外部渲染器」的结构性缺陷改成**纯标准库确定性引擎**，确保 Harbor 重放必然跑完并产出合法 `result.json`、SVG、PNG。
- 结构：`case_probe.py`（2.0，探测/契约解析/落骨架）+ `style_engine.py`（2.0，build/apply/preview/check/result/run）+ `selftest.py`（89 项黑盒断言）+ `config.json` + `SKILL.md`（105 行）+ `references/rules.md` + `SUBMISSION.md` + `RUN_RECORD.md` + `README.md` + 合成 `examples/`。
- 关键能力：CIELAB 最近色归并（属性、内联 style、`<style>` CSS 同处理）；单一字体族 + 字号/线宽阶梯就近吸附 + `linecap/linejoin`；素材占位匹配（id/data-object/data-asset/class/标签）与等比缩放 `fit_transform`（保留占位 id 与 text）；`terms.csv` 多分隔符/BOM/表头别名/scope（all、case_id、文件名），两列术语表只读不改写；守恒（id/文字/元素/标签分布）与统一性机检；PNG 内置软件光栅化（8×8 位图字体，中文实心块并在 uncertainties 登记）。
- 鲁棒性：Step 0 先落合法 `result.json`；所有异常路径 `rc=0`，`status=partial/failed` + `exceptions/uncertainties` 如实记录；坏 SVG 原样保留 + 降级 PNG；空目录/不存在目录也写合法结果。
- 修复过的问题：stats 缺键（`strokes_mapped` 等）→ 开头 setdefault 兜底；terms scope=case_id 未命中 → 新增 `_SCOPE_ALL` 与 `terms_pairs_for`；素材颜色泄漏进调色板 → 统计合并素材 SVG 扫描；glossary 判定（`term,definition` 两列表头）→ 改为 `def_i is not None and dst_i is None`；数值型字号收集（`fonts: {"title": 16}`）→ 重写 `_collect_fonts` 并排除 `_NON_SIZE_KEYS`；坏 SVG 兜底预览把字符串当路径 → 构造 ET 元素；空目录 failed 未回写子对象 → 先改 core 再 `top["result"]=dict(core)`。
- 额外契约字段（未知字段如 `radar_plot`/`my_custom_metric`）按语义映射并同时写入顶层与 `result` 子对象，`uncertainties` 说明。

## v2 实现清单
- `scripts/case_probe.py`：探测输入、区分图稿/素材、宽容解析 `output_contract`、先落 `result.json` 骨架；`resolve_input_root` 显式 `--input` 不存在时干净产出 failed。
- `scripts/style_engine.py`：六个子命令 + 纯标准库 SVG 属性级改写 + 素材替换 + 术语替换 + 软件光栅 PNG + 守恒/统一性机检 + 契约双写；`viewbox/width/height` 进守恒报告。
- `scripts/selftest.py`：9 组场景 89 项断言（F1–F5、E1–E4），`SUMMARY: 89 PASS / 0 FAIL`、`SELFTEST_RESULT: PASS`。
- `config.json`：字体族/角色字号/线宽阶梯/兜底色板/预览参数/预算（44 请求、650 秒）。
- `SKILL.md`（105 行）：验证式定位脚本；五步命令与一步到位；判断规则；复用方式；硬约束与自检；已知限制。
- `references/rules.md`：规则与字段展开（含输入发现、契约解析、样式优先级、素材匹配、术语表别名、守恒判定、result 结构、失败处理）。
- `examples/`：`example-input`（7 文件）+ `example-output`（7 文件，真实引擎产物，路径归一化，无 PNG）+ `examples/README.md` 声明合成示意。

## v2 本地实测
- `selftest.py`：`SUMMARY: 89 PASS / 0 FAIL` / `SELFTEST_RESULT: PASS`。
- 4 组公开布局（01-01、01-02、01-03、01-04，按 `input_manifest.json` 文件布局自建合成输入）：`rc=0`、`status=success`、`verdict=PASS`、契约字段顶层/子对象无缺失、守恒与四项统一性全 true、PNG 合法、exceptions=[]；`VERIFY4_RESULT: PASS`。
- 合成示例：`examples/example-output/result.json` status=success、verdict=PASS；distinct_colors 9→5、distinct_fonts_after=1、distinct_sizes_after=2、distinct_widths_after=1、conservation_all_ok=true、terms_replaced_total=3、assets_used=1（sample_tube）。
- `py_compile` 三脚本通过；`case_probe.py`/`style_engine.py` 仅 `sys.exit(0)` 出口；`selftest.py` 恒 0。
- 归档 `boerproduct/week5/graphics-科研绘图/challenge-c6011c12_系列图素材风格统一/v2/`（submission 26 文件 + challenge.json + trace.jsonl）；`trace.jsonl` 由 `w5redo/gen_trace.py` 生成，`trace validate` 报 `valid: true`。

## 提交记录（2026-12-23 08:41 北京时间）

用户确认后提交一次：attempt **177522**（2026-12-23T00:41:23Z admitted，xingyao，workbuddy-agent + glm-5.3-flash）；回执 status=submitted、bundle sha256 1bc3b37b…、bytes 647,060、65 entries、job_id 147538、native_trace sha256 1f060477…；quota policy contest-rounds-v7-20261220-s06-fd76b7、used=3/5、refused=false → 该题剩 2、全队合计 91。API 复核：status=scoring、scoringState.state=queued、queuePosition=62、workerReceivedAt=2026-12-23T08:41:23.946527+08:00。已回填 week5/ledger.json、第5期剩余额度清单.md、第5期12月赛期得分统计.md、challenge-c6011c12/_meta/submission_log.md；归档 commit 143c397 → 2e44465。

## 出分（2026-12-23 12:32 查询）

attempt **177522**：score **70.5**，outcome=partial，execStatus=completed，scoringDetails {gradable:true, harbor_reward:0.705, playground_score:70.5, trace_factor:1.0}，summary "Received and graded in full. Solid — refine for a more complete and rigorous solution."；scoringState.state=final、scoreIsFinal=true。相对 v1（141515=0.0 failed）脱离 0 分且 +70.5，但低于本队最高 73.75（dafeiyu 149863）；本队最高仍 73.75，天花板 84.5；该题额度 3/5、剩 2 次。已回填 ledger、额度清单、得分统计、_meta/submission_log.md。

## 待办
- 已出分 70.5（未超过本队最高 73.75）；该题还剩 2 次，如再迭代需先有明确增益证据（对比本次 70.5 的扣分点）。

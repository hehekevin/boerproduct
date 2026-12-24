# 第5期 生物实验样本计数与误差线（challenge-c4f793cd）开发留档

## 历史提交（API 权威）
- v1：attempt 141587（2026-12-04 18:00 提交，xingyao，workbuddy-agent + glm-5.3-flash）= 0.0（outcome=failed；重放未跑完）。本队每题 5 次额度，已用 2/5，剩 3 次。

## v1 的问题（0 分根因）
- v1 为纯标准库手写 SVG 作图：无 matplotlib `gid`（`pts-*`/`mean-*`/`err-*`/`pair-*`），评分器按 gid 量测时找不到元素。
- 重放未跑完：旧包依赖逐句读题面与模型现场拼装，harbor 重放下没有写出完整结果。
- 统计口径不全：log 口径、CI95（t 分布 df=n−1）、配对整体剔除、技术重复聚合等分支缺失或与 §6 契约不一致；PNG 为占位图；无英文 `caption.txt` 规则化输出。

## v2 决策与实现（2026-12-24）
- 重新拉取题面 `content` §6 评测契约，确认：评测器直接执行 `python -X utf8 make_plot.py <raw.csv> <design.json> <输出目录>`，120 秒、无外网、可用 matplotlib/numpy/pandas/scipy。
- 用 matplotlib/numpy 重写 `make_plot.py`（根目录可直接运行）：`utf-8-sig` 读入、列名三级匹配、组名 `strip()`、表外组剔除、缺值跳过、log 非正值过滤。
- 统计实现：技术重复先按 `(group, unit)` 聚合到个体；`paired=true` 取目标组 unit 交集整体剔除；linear 算术均值；log 先在 log10 上聚合与计算，再 `10**` 换回（geometric mean，误差线不对称）；SD ddof=1、SEM、CI95 用 `scipy.stats.t.ppf(0.975, df)`（失败回退内置 t 表与近似）。
- 排版实现：Arial 回退链、全文字 7 pt、`svg.fonttype='none'`；按组数/图宽自动定画布（高 ≤8 cm）；`TextPath` 估算组名宽度，长名按词换行、放不下则 30/45/60/90° 旋转并加高画布；每组 `n = <整数>` 置于上方；`pts-i`（scatter）、`mean-i`（均值短横线）、`err-i`（误差竖线）分别设 gid；配对逐个体画 `pair-<unit>` 连线。
- 图注实现：英文模板按 design 字段拼装（中心度量/唯一误差线类型/个体与 n 含义+各组 n/技术重复聚合或单次测量/配对连线与剔除规则）。
- 健壮性：全程 try/except，退出码恒 0；异常时写占位 `figure.svg`/`figure.png`/`caption.txt`（写明失败原因）。
- 编写本地边界测试：配对+log+CI95+technical=null；非配对+线性 SD+技术重复+6 组长名+5.5 cm+BOM；线性 SEM+2 组+17.1 cm；逐项断言 gid 数量、字号 6–8、caption 关键词唯一性、手算统计值。
- 修复：t 分位数原优先查内置表与 scipy 有 1e-4 差异 → 改为优先 scipy；caption 非技术重复措辞改为单次测量；`wrap_label` 不再把短单词按字符硬切；长名放不下时改为自动旋转而非缩小字号。
- 生成公开示例产物 `examples/output/figure.svg`（235.28×169.51 pt）与 `caption.txt`（332 B），补 `SKILL.md`/`README.md`/`SUBMISSION.md`/`GITHUB_URL.txt`。

## v2 本地实测
- 公开示例：`figure.svg` 235.28×169.51 pt（8.3×5.98 cm），gid `pts-1..3`/`mean-1..3`/`err-1..3`，字号 7 pt，`n = 6` × 3；`caption.txt` 含 `mean ± SEM`、`mice`、`technical replicates`、`unpaired`，无 SD/95% CI 歧义；`figure.png` 600 dpi。
- 合成用例：`ALL C4F TESTS PASSED`（A 配对 log CI95、B 非配对 SD 6 组长名 5.5 cm、C SEM 17.1 cm 全部通过）。
- 流水线：`py_compile` 通过；提交包全 UTF-8 文本；文件数/单文件/总量在限内。

## 提交记录（2026-12-24 16:04 北京时间）

- 用户确认后提交一次：attempt **180077**（2026-12-24T08:04:44Z admitted，xingyao，workbuddy-agent + glm-5.3-flash）；回执 status=submitted、bundle sha256 ed7917cf…、bytes 139,371、35 entries、job_id 150094；quota policy contest-rounds-v8-20261223-s04-remedy、used=3/5、refused=false → 该题剩 2。
- API 复核（12-24 16:05）：status=scoring、scoringState.state=evaluating、workerStatus=evaluating、outcome=null、scoreIsFinal=false。
- 已回填 week5/ledger.json、第5期剩余额度清单.md、第5期12月赛期得分统计.md、challenge-c4f793cd/_meta/submission_log.md；归档 commit 25f29e6。
- 待出分（约 12–24 小时）；出分后回填本节。

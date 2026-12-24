# 第5期 电池充放电循环作图（challenge-c855eb23）开发留档

## 历史提交（API 权威）
- v1：attempt 141581（2026-12-04 18:00 提交，xingyao，workbuddy-agent + glm-5.3-flash）= 0.0（outcome=failed；重放未跑完）。本队每题 5 次额度，已用 3/5，剩 2 次。

## v1 的问题（0 分根因）
- v1 为纯标准库手写 SVG：无按契约设置的 `gid`（`chg-n`/`dchg-n`/`cyclabel-n`/`retention`/`ce`），评分器按 gid 量测失败；PNG 为占位。
- 重放未跑完；CSV 列名变体、单/双容量列、缺工步列按电流符号、CC+CV 拼接、缺圈缺半圈、保持率/CE 口径等未按 §6 契约完整实现。

## v2 决策与实现（2026-12-24）
- 重拉题面 `content` §6 契约与公开资料 `任务书.md`：评测器直接执行 `python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>`；评分用 7 份未见数据，每份全对才算通过（得分 = 通过份数 / 7）；限时 120 秒、无外网、仅预装 matplotlib/numpy/pandas/scipy。
- 用 numpy/pandas/matplotlib 重写 `plot_cycles.py`：列名归一化匹配（圈号/工步/电压/电流/容量列，排除 efficiency/retention 等干扰列）；单位从列名 `()`、`/`、`[]` 提取并换算（Ah/mAh/mA.h/uAh、mV/V）；工步列可缺省并按电流符号判别；静置严格剔除。
- 容量双形态：单列每工步归零 → 在步标签变化或容量回落处分段累加；充放双列每圈清零累计 → 充电行/放电行各取己列；每条半圈曲线从 0 比容量起（首点 >0 时补 (0, y0)）。
- 指标：保持率按 `retention_of` 与 `retention_base_cycle`（缺基准回退首个有值圈）；库仑效率按 `coulombic_efficiency` 分子/分母；缺圈/缺半圈不画对应 CE 或保持率点；`cycles` 中不存在圈不画不标。
- 渲染：`svg.fonttype='none'`、Arial 回退链、刻度/图例 6 pt、轴标签 6.8 pt；图宽严格 `width_cm`；10 色定性色板逐圈区分；充电实线 `chg-n`、放电虚线 `dchg-n`、图例文字 `cyclabel-n`；`retention`（圆点，左轴 `Capacity retention (%)`）与 `ce`（方块，右轴 `Coulombic efficiency (%)`）分设 twin 轴。
- 健壮性：退出码恒 0；异常写占位 `figure.svg`/`figure.png`。
- 修复：`compute_all` 调 `join_half` 元组字段数不匹配（4 vs 5）导致示例走占位图 → 统一为 5 元组并重写单/双列拼接函数；清理重复的 `rows_is_charge`；`find_kind_col` 别名支持 `U (V)`/`Ewe/V`/`<I>` 等写法；左/右纵轴 labelpad 加大，消除 8.3 cm 宽下 3 字符刻度（如 `3.6`）与纵轴标签的贴边。
- 编写本地测试：公开示例 + 5 组合成场景（CC+CV 拼接与缺圈缺半圈；双容量列+中文工步+mV/Ah+17.1 cm+charge 口径；无工步列按电流符号+先放后充；9 圈图例两行与颜色唯一；500 圈 4000 行规模与基准缺失回退）；解析 SVG 断言 gid/字号 5–7/宽度/文字不出画布不重叠/点数与数值。
- 示例产物：`示例出图/figure.svg`（公开示例完整输出 69,675 B）；`examples/` 放公开请求与 `example.csv` 前 10 圈子集（84 KB，原 883 KB 超单文件上限）+ 子集输出 SVG；补 SKILL/README/SUBMISSION/GITHUB_URL。

## v2 本地实测
- 公开示例：约 3 s；figure.svg 235.28×300.47 pt（8.3×10.60 cm，69,675 B）；gid `chg-*`/`dchg-*`/`cyclabel-*` × 6、`retention` 100 点、`ce` 100 点；字号 6 / 6.8；第 1 圈充 224.0 / 放 196.0 mAh g⁻¹，第 100 圈充 175.9 / 放 175.5；保持率第 100 圈 89.56%，CE 首圈 87.49%、第 100 圈 99.81%。
- 合成用例：`ALL C85 TESTS PASSED`（cv / dual / sign / many / big 五组全部 PASS，单组 2.4–3.1 s）。
- 流水线：`py_compile` 通过；全 UTF-8 文本；包内无 PNG/PDF/TIFF。

## 提交记录（2026-12-24 16:04 北京时间）

- 用户确认后提交一次：attempt **180079**（2026-12-24T08:04:57Z admitted，xingyao，workbuddy-agent + glm-5.3-flash）；回执 status=submitted、bundle sha256 f84afd5b…、bytes 514,317、37 entries、job_id 150096；quota policy contest-rounds-v8-20261223-s04-remedy、used=4/5、refused=false → 该题剩 1。
- API 复核（12-24 16:05）：status=scoring、scoringState.state=evaluating、workerStatus=evaluating、outcome=null、scoreIsFinal=false。
- 已回填 week5/ledger.json、第5期剩余额度清单.md、第5期12月赛期得分统计.md、challenge-c855eb23/_meta/submission_log.md；归档 commit 25f29e6。
- 待出分（约 12–24 小时）；出分后回填本节。

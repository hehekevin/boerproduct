# 第5期 荧光显微组图比例尺（challenge-b4718418）开发留档

## 历史提交（API 权威）
- v1：attempt 141583（2026-12-04 18:00 提交，xingyao，workbuddy-agent + glm-5.3-flash）= 0.0（outcome=failed；重放未跑完）。本队每题 5 次额度，已用 2/5，剩 3 次。

## v1 的问题（0 分根因）
- v1 为纯标准库手写 SVG：没有按契约用 matplotlib 设 `gid`（`img-i-k`/`merge-i`/`chlabel-k`/`name-i`/`scalebar-i`/`scalelabel-i`），评分器按 gid 量测失败。
- 重放未跑完，且 `figure.png` 为占位、`figure_info.json` 字段与显示范围口径不完整。

## v2 决策与实现（2026-12-24）
- 重拉题面 `content` §6 契约：评测器直接执行 `python -X utf8 make_figure.py <输入目录> <输出目录>`，120 秒、无外网；环境只有 Pillow（无 tifffile/scikit-image）；须输出 figure.svg（svg.fonttype='none'）/figure.pdf/figure.png(300 dpi)/figure_info.json。
- 用 matplotlib/numpy/Pillow 重写 `make_figure.py`：`Image.open().tag_v2[270]` 解析 OME-XML（实体解码、单位换算、默认 16 bit/µm）；同名 JSON 元数据（键名去大小写/下划线/空格递归匹配）；`seek(i)` 逐页读 16 位多页 TIFF。
- 通道映射：按通道名对齐各样品页（页序可不同），列按发射波长升序；每通道跨样品池化 min/max 作统一显示范围并写入 `figure_info.json`（满足 min≤中位数、max≥p99）。
- 伪彩与合成：<490 蓝、490–560 绿、560–640 品红、≥640 灰白；≥2 通道才画 Merge（归一化伪彩相加截断），单通道不画。
- 比例尺：按各样品自身 `pixel_size_um` 枚举 `1/2/5×10ⁿ` 且占图宽 8%–40%；黑底条+白芯，`scalebar-i`；标注 `µm`/`nm` 禁用 `um`，放不下自动移到条右侧（`scalelabel-i`）。
- 排版：`TextPath` 实测列标题/样品名宽度，标题 7→6 pt，仍超宽旋转 90° 并加高顶部；样品名单行原样+自适应左边距；`svg.fonttype='none'`、Arial 回退链；SVG 保存时按最小子图尺寸提高嵌入位图 dpi（上限 2000），PDF/PNG 300 dpi。
- 健壮性：退出码恒 0；异常写出占位 SVG/PDF/PNG 与带 `error` 的 figure_info.json。
- 编写本地校验脚本：解析 SVG 校验图宽 ±0.05 cm、gid、字号 6–8、文字不出画布且两两不重叠（含 rotate/translate 文本）、`<image>` 宽高比误差 <1%、比例尺跨度 8%–40% 且与标注换算误差 <1%、figure_info 与池化统计一致；3 组合成场景（3 样品 2 通道混合元数据/反向页序/大小写乱写；单通道竖图；4 样品 4 通道长名窄图）。
- 修复：OME `PhysicalSizeX` 单位未换算（测试数据写错值）→ 核对换算链路；4 通道 8.3 cm 标题 7 pt 重叠 → TextPath 实测降 6 pt/旋转 90°；矮行 `<image>` 取整导致宽高比 2.2% → SVG 单独按最小子图提高 dpi 后 <1%；比例尺标签遮挡 → above/beside 两种布局自动切换。
- 生成示例：`examples/public_example/`（公开示例文本输入 + 真实 figure_info.json）、`examples/make_demo_inputs.py` + `examples/demo_synthetic/`（192×192 合成演示，SVG 319 KB 可入包）；补 SKILL/README/SUBMISSION/GITHUB_URL。

## v2 本地实测
- 公开示例：约 3.6 s；figure.svg 484.72×251.50 pt（17.1×8.87 cm，2.09 MB）；gid 17 类齐全；figure_info.json：两样品 0.108 µm、12 bit；DAPI 43–1861、Alexa Fluor 488 42–2192、Alexa Fluor 568 31–2923；比例尺 `10 µm`；字号 6.2/7 pt；嵌入位图 458 px ≥ 423 px。
- 合成用例：`ALL B47 TESTS PASSED`（A/B/C 三组全部 PASS，overlaps: []，耗时约 12 s）。
- 合成演示：figure.svg 235.28×158.32 pt（8.3 cm），319,674 B；figure_info.json：0.16/0.32 µm、12/14 bit、DAPI 13–1847、GFP 2–639。
- `py_compile` 通过；包内全 UTF-8 文本（TIFF 为二进制未入包）。

## 提交记录（2026-12-24 16:04 北京时间）

- 用户确认后提交一次：attempt **180078**（2026-12-24T08:04:50Z admitted，xingyao，workbuddy-agent + glm-5.3-flash）；回执 status=submitted、bundle sha256 3a472ac7…、bytes 785,867、39 entries、job_id 150095；quota policy contest-rounds-v8-20261223-s04-remedy、used=3/5、refused=false → 该题剩 2。
- API 复核（12-24 16:05）：status=scoring、scoringState.state=evaluating、workerStatus=evaluating、outcome=null、scoreIsFinal=false。
- 已回填 week5/ledger.json、第5期剩余额度清单.md、第5期12月赛期得分统计.md、challenge-b4718418/_meta/submission_log.md；归档 commit 25f29e6。
- 待出分（约 12–24 小时）；出分后回填本节。

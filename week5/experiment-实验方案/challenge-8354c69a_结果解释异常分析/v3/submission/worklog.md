# worklog — challenge-8354c69a（实验结果解释与异常分析 v3）

日期：2026-12（第5期）。题面要求：五段结论（结果趋势 / 异常点 / 可能原因 / 复核步骤 / 后续实验建议）+ 输出要求表三行（实验方案设计 = 假设/变量/对照/步骤/参数/资源/判读标准；依据与风险；确认项 = 安全/伦理/设备可用性/专家确认）；真实材料含 197 条弯曲曲线、Iris 5 折×2 估计器计算实验、Cefixime 12-sheet 工作簿 + 论文全文 + MATLAB 脚本。v2 基线 69.67 分线，v3 目标是把真实文件的每一类都能读、每个结论都有依据、并有可复现的增益对照。

## 一、v2 的短板（本轮要解决的）
- 提取层只读 sheet1 与每行首个数值列：197 列宽表只出 2 条 series、12 sheet 工作簿只认 12 行、`.m` 与 PDF 全文未解析。
- 异常只做 outlier/jump，没有饱和截顶与重复内偏离；无重复时没有 n=1 不可判的声明。
- 分组对比的因子/区组选择粗糙：把每水平 n=1 的 sample 当因子两两相减（28 对无意义比较），把与 batch 嵌套的 sample 当配对区组（11 对全 0 区组）。
- 原因排序不看维度是否恒定（单 seed 时 seed=1 被当强聚集）；无区组/嵌套比较逐序列重复列原因。
- 交付只有五段：没有 plan/risks/confirmations 三块；机检只有 4 条；无两臂对照。

## 二、v3 实现（7 主链脚本 + 1 消融脚本，SKILL.md 83 行）
- `build_skeleton.py`：第 0 步落骨架，新增 replicate_rel_dev 阈值与 group_compare/data_flags/conflicts/plan/risks/confirmations 占位键。
- `data_extract.py`（1056 行）：宽表拆列（time + s001..s197 → 200 条 series）、xlsx 逐 sheet 解析、`.m` 矩阵/向量/范围/标量参数/调用、PDF zlib+Tj 抽文与数字单位 facts、单位识别与 4 类冲突、扫描文件跳过 case.json 本体、material_gaps 带原因。
- `trend_stats.py`（459 行）：趋势/拐点/平台/偏离 + 重写分组对比——因子只取设计维（estimator/group/batch/channel/site/split/seed），区组只取与因子交叉的维，嵌套时写 nesting_note 并退化合并均值，只有单位维时只出组汇总 0 对比较；有区组给配对差/胜场/丢一敏感性。
- `anomaly_detect.py`（419 行）：outlier/jump/saturation（最大值平台或 6 个上限常量）/replicate_deviation；记录 dim_levels 与 replicate_coverage；range 序列不判异常。
- `cause_rank.py`（375 行）：维度聚集（跳过恒定维）、饱和截顶、重复偏离、组间配对（丢一稳定=强；方向不一致/0 区组=中）、无区组与嵌套比较按 (因子,对,口径) 聚合成一条、冲突、高偏离、单位缺失；无证据回落证据不足。
- `recheck_followup.py`（438 行）：补齐四要素复核（异常点/维度元数据/饱和量程/重复记录/组间各分支/冲突/缺口/n=1/边界点）、后续建议、plan/risks/confirmations 三块。
- `verify_check.py`（425 行）：12 条机检（新增阈值口径一致、冲突双列、n=1 声明、饱和必配候选、组间依据、复核四要素、缺口同步），退出码恒 0。
- `examples/ablate_compare.py`（278 行）：同输入两臂对照（完整管线 vs 仅均值基线），两臂各跑一遍同一套 12 条校验器出逐项 delta。

## 三、实测与缺陷修复（全部发生在提交前）
- 手写 PDF/XLSX 夹具生成器（`_meta/selftest_v3.py`）构造 6 类夹具：iris（5 折×2 估计器×2 重复 + fold3 重复偏离）、wide（time+197 列 + 3 列重复表）、xlsx12（12 sheet + Exp05 单位列冲突）、matlab、paper（文本层 PDF + 压缩流 PDF + 无文本层 PDF + yield 表）、broken（坏 xlsx/空 csv/.xls/txt）。
- 修：宽表被随行 time 列误判为非宽表 → 改 non_time_keys 判定，wide 场景 series 2→200；MATLAB 范围向量被当测量值判跳变 → 加 role=range 跳过，matlab 异常 1→0；坏 xlsx 文案改为保留解析失败原因；case.json 被当数据文件 → scan_files 排除。
- 修：`except Exception` 捕不到 argparse 的 SystemExit → 7 脚本统一改 `except (Exception, SystemExit)`，畸形调用退出码恒 0。
- 修：0 个可配对区组时 mean_paired_diff 为 None 导致校验器误报 → 四脚本协同（trend 专用条目 / cause 无法配对候选 / recheck 补交叉区组 / verify 允许 note 说明的 None）。
- 修：分组对比因子/区组选择 —— paper 的 sample 被当因子出 28 对无意义比较（改后 0 对、只出组汇总）；xlsx12 的 sample 嵌套 batch 全落 0 区组（改后因子=batch、note 写明嵌套、11 条同口径比较在 causes 聚合为 1 条）。
- 修：iris 单 seed 时 seed=1 被当「强聚集」→ anomaly_detect 记录 dim_levels，cause_rank 跳过恒定维，causes 不再出现「随机种子[1]」。

## 四、实测数字（2026-12 本机，Python 3.13，仅标准库）
- 自检 `_meta/selftest_v3.py`：8 场景 77 条断言 0 失败；embedded/iris/wide/xlsx12/matlab/paper 六场景 verify PASS 12/12；broken 场景缺报告如实 FAIL（failed=five_segments, report_len）且 gap 4 条；cli 场景 12 次畸形调用退出码全 0。
- 场景要点：iris 配对比较 1 对，knn 在 5/5 个 split 区组内低于 svm、丢一范围 [-0.22625,-0.205] 稳定 → 强候选；wide 200 条 series、检出 10 个异常（jump 4/outlier 1/saturation 5）、3 条跨来源数值冲突；xlsx12 12 表 19 序列（宽表拆 8 列）、unit_within_series 1 条；matlab 4 序列 + 参数 Fs/cutoff + 调用 load/plot/polyfit；paper 3 篇 PDF 抽文（含压缩流）、gap 1（scan.pdf 无文本层）、paper_vs_data 冲突 2 条。
- 两臂消融（6 场景，同一套 12 条校验器）：完整臂全 PASS 12/12；基线臂 FAIL 9–10/12；delta 例：example 异常 +3/复核 +3/风险 +2；iris 异常 +2/组间 +1/复核 +8；wide 异常 +10/冲突 +3/复核 +12；xlsx12 组间 +11/冲突 +1/复核 +14；paper 冲突 +2/复核 +5/后续 +4。
- v2 vs v3 同夹具回归：iris 异常 0→2（replicate_deviation）；wide series 2→200、异常 0→10；xlsx12 series 1→19、表 0→12、比较 0→11、冲突 0→1；matlab series 0→4；paper 论文 0→3、gap 0→1、冲突 0→2。两臂退出码全 0。
- 包体：16 个文件 248623 字节（8 脚本含 ablate + SKILL/README/SUBMISSION/rules + 2 示例 json + worklog + GITHUB_URL），最大脚本 47KB，总量 <250KB，SKILL.md 84 行（预检口径），全部 UTF-8 无凭证，precheck ok=true。

## 五、诚实边界
- 不做显著性检验（只给配对胜场、丢一敏感性与 z 值）；不 OCR；不解 .mat 二进制与旧 .xls。
- 消融是机制消融（同输入两臂），不是平台白板对照；examples/ 为合成虚构示意，不预置正式答案。
- 确认项一律「待人工确认」；n=1 明示不可判；机理归因每条标相关≠因果。

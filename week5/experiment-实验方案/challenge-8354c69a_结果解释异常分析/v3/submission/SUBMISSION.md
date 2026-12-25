# SUBMISSION — exp-result-anomaly v3（challenge-8354c69a 实验结果解释与异常分析）

## 好任务

题目表面写「实验方案设计（datasets 标签）」，正文要求的却是**实验结果解释与异常分析**五段结论：结果趋势与分组对比、异常点定位、可能原因、复核步骤、后续实验建议；输出要求表另列三行——实验方案（假设/变量/对照/步骤/参数/资源/判读标准）、依据与风险、确认项（安全/伦理/设备可用性/专家确认）。真实材料有三类硬骨头：197 条弯曲曲线宽表（raw bending traces）、Iris 5 折 × 2 估计器 × 2 重复的 5-split 计算实验、Cefixime 12-sheet 工作簿 + 论文全文，另有原始样本工作簿与 MATLAB 脚本。题面严令：不得编造湿实验测量、原因或重复；保留单位/方法/阈值歧义。

真实难点有三处：

1. **数据是挂载的文件而不是内嵌 JSON**：`/input` 下是宽表 CSV、多 sheet XLSX、`.m` 脚本、带文本层或无文本层的 PDF；不逐类解析就只能凭文件名猜内容。
2. **「不编造」要落到机制上**：每个异常点要有观测值/基线/阈值/记录索引；每条原因要有支持证据、排除证据、相关≠因果；每组对比要说明是配对差还是合并均值；无重复必须写明 n=1 不可判；读不了的文件如实登记缺口。
3. **题面要「方案 + 依据与风险 + 确认项」三块，但脚本只应做机械推导**：假设来自前 3 条原因候选，变量来自异常维度与组间因子，步骤来自后续建议，确认项一律「待人工确认」并写清脚本为何不能代替。

## 好作品

交付一套纯 Python 3 标准库的 7 步流水线（7 个主链脚本 3371 行 + 1 个消融脚本 278 行，`SKILL.md` 83 行，`references/rules.md` 67 行），每个 result 键只归一个脚本：

- **Step 0 `build_skeleton.py`**：先落含 output_contract 全字段的 `result.json` 骨架（含 `group_compare/data_flags/conflicts/plan/risks/confirmations` 占位与 `replicate_rel_dev` 默认阈值），此后任何脚本失败仍可交付。
- **Step 1 `data_extract.py`（1056 行）**：把 `/input` 统一成 `work/data.json`——长表每数值列一条 series 并结构化维度键；宽表多数值列逐列成序列（`shape=wide_column`，>400 列截断）；XLSX 纯标准库解 `workbook.xml+rels` **逐 sheet** 解析（共享串/inlineStr）；MATLAB `.m` 解析矩阵逐行、向量、范围（`0:0.1:1` → `matlab_range`，`role=range`）、标量参数与函数调用；PDF 用 `zlib+Tj/TJ` 抽文并抽「数字+单位」facts，无文本层登记 gap；识别表头/后缀/unit 列单位，单位冲突与跨来源同名读数不一一律写入 `conflicts`（四类：`unit_within_series / unit_across_sources / value_across_sources / paper_vs_data`）；读不了的文件（坏 xlsx/空 csv/.xls）记 `material_gaps` 含原因；`case.json` 本体不计数据文件。
- **Step 2 `trend_stats.py`（459 行）**：走势/拐点（转向 ≥0.5×SD 才报）/平台期/偏离；分组对比重写选因子与区组规则——**因子只取设计维**（estimator/group/batch/channel/site/split/seed 按优先级），**区组只取与因子交叉的维**（≥1 块同时含两水平，replicate 编号不作区组）；有区组给逐区组配对差、胜场、方向、丢一区组范围与稳定性；候选区组与因子嵌套（sample 只属一个 batch）→ 不强行配对，写 `nesting_note` 并退化为合并均值且提示补交叉区组；只有单位维（每水平 n=1）→ 只出 `group_summary`、0 对比较。
- **Step 3 `anomaly_detect.py`（419 行）**：outlier（|z|>3）/jump（相邻相对变化>50%）/saturation（最大值连续 ≥3 次或触 6 个常见上限常量）/replicate_deviation（同单元重复偏离 >20%）；每条带 `object_ref/dims/observed_value/threshold_used/baseline/deviation/evidence_location`；记录每维水平数 `dim_levels` 与 `replicate_coverage`；range 序列不判异常。
- **Step 4 `cause_rank.py`（375 行）**：按证据强度排序候选原因——维度聚集（跳过恒定维：只测 1 个 seed 时 seed=1 不算聚集）、饱和/截顶、重复内偏离、组间配对（n≥2 且丢一稳定=强）、方向不一致/0 可配对区组、无区组或嵌套比较按 (因子,对,口径) **聚合成一条**并注明跨序列方向是否一致、来源冲突、高偏离≥100%、单位缺失；无证据回落「证据不足」。
- **Step 5 `recheck_followup.py`（438 行）**：补齐四要素复核（动作/对象/字段/判读标准，来源覆盖异常点、维度元数据、饱和量程、重复记录、组间各分支、冲突、缺口、n=1、边界点）、后续建议，并机械拼出三块——`plan`（objective/hypothesis/variables/controls/steps/parameters/resources/readout_criteria）、`risks`（来源=原因因果风险/饱和/重复/组间过度概括/冲突/缺口）、`confirmations`（四项均「待人工确认」+ 原因）。
- **Step 6 `verify_check.py`（425 行）**：12 条机检——`five_segments / report_len(≥200 去空白) / contract_fields / status_verdict / thresholds_declared（两段阈值一致）/ anomaly_traceability（record 索引须在 n 内）/ conflict_two_sided / n1_declared / saturation_marked / group_basis / recheck_four_elements / gap_and_flag_sync`；退出码恒 0，结论写 JSON 并 `--emit-into` 回写 `validator_verdict/checks_passed/self_check`。
- **两臂对照 `examples/ablate_compare.py`**：同一输入分别跑「完整管线」与「仅均值基线」（只给 n/均值/sd，不检测异常、不配对、不出计划/风险/确认项），两臂各过同一套 12 条校验器，输出逐项 delta；脚本注明是机制消融不是平台白板对照。
- 配套：`README.md`（生态十项 + 9 条实测退出码 0 的自检命令）、`references/rules.md`（v3 判定口径与异常处置表）、`examples/example-case.json` + `example-result.json`（合成虚构，非正式答案）。

相对 v2 基线（同仓库上一版，已归档 `.../v2`）：v2 只读 CSV 首 sheet 首个数值列、无饱和/重复判定、分组对比因子区组选择粗糙、无三块交付、机检仅 4 条。v3 保留旧版目录不覆盖，新建 `v3/` 重写上述 7 个脚本并新增 1 个消融脚本与示例成品。

## 好效果

**本地已测**（`_meta/selftest_v3.py` 手写夹具：6 类数据 + 坏文件 + 畸形调用，共 8 场景 77 条断言 0 失败，Python 3.13，Windows，仅标准库）：

- **iris（5 折 × 2 估计器 × 2 重复 + fold3 重复偏离）**：1 条 accuracy 序列；检出 `replicate_deviation` 2 个（阈值 0.2）；配对比较主因子=estimator、区组=split、5 个区组，`knn 在 5/5 个 split 区组内低于 svm`，丢一区组范围 `[-0.22625, -0.205]`、`drop_one_stable=true` → 强候选「组间差异候选」；原因不含恒定维 `随机种子[1]`；verify PASS 12/12。
- **wide（time + 197 列宽表 + 3 列重复表）**：200 条 series（宽表 200 列逐列）；检出 10 个异常（`jump 4 / outlier 1 / saturation 5`，s005 触发 `cap_constant=100` 与 `max_plateau_min_points=3`）；3 条跨来源数值不一致冲突 `value_across_sources`；原因含饱和/截顶、复核含量程/截顶核对；verify PASS 12/12。
- **xlsx12（12 sheet 工作簿，Exp05 含单位列冲突）**：12 表全解析，19 条序列（宽表 sheet 拆 8 列，单位 `mg`）；Exp05 `unit="%|mg/mL"` → `unit_conflict` flag 1 + `unit_within_series` 冲突 1；11 条序列各 1 对 batch 比较，因 sample 嵌套 batch 全部标「嵌套不可配对」并退化为合并均值，causes 聚合为 1 条「跨 11 条序列（方向跨序列不一致）」；verify PASS 12/12。
- **matlab**：`.m` 识别 1 个文件，参数 `Fs/cutoff`，调用 `load/plot/polyfit`，4 条序列（3 行矩阵 + 1 条范围向量）；范围向量不判异常（0 异常）；verify PASS 12/12。
- **paper**：`paper.pdf` 抽文 185 字 / 1 页 / facts 3 条（含 88.0 %），zlib 压缩流 `paper_z.pdf` 抽文 96 字；`scan.pdf` 无文本层 → gap 1 并同步 `uncertainties.unverifiable`；`paper_vs_data` 冲突 2 条（均值 88.0 vs 数据 72.025、最大值 91.5 vs 数据）；yield 表 sample 每水平 n=1 → 0 对组间比较、只出组汇总；verify PASS 12/12。
- **broken（坏 xlsx/空 csv/.xls/txt，无报告）**：7 脚本退出码全 0；gap 4 条（`xlsx 解析失败: File is not a zip file` 等）；verify 如实 FAIL 且点名 `five_segments, report_len`，不伪造通过。
- **cli（12 次畸形调用：无参、不存在/损坏 result）**：退出码全 0 并如实写 JSON。
- **两臂机制消融（同一套 12 条校验器，6 场景）**：完整臂全部 PASS 12/12，基线臂全部 FAIL 9–10/12。逐项 delta：example 异常 +3 / 复核 +3 / 后续 +1 / 风险 +2 / verify +2；iris 异常 +2 / 组间 +1 / 复核 +8 / 后续 +4 / 风险 +4；wide 异常 +10 / 冲突 +3 / 复核 +12 / 后续 +5 / 风险 +6；xlsx12 组间 +11 / 冲突 +1 / 复核 +14 / 后续 +4 / 风险 +5 / verify +3；paper 冲突 +2 / 复核 +5 / 后续 +4 / 风险 +5 / gap +1 / verify +3；matlab 复核 +2 / 后续 +2 / 风险 +2 / verify +2。
- **v2 → v3 同夹具回归（两臂退出码全 0）**：iris 异常 0→2（replicate_deviation）；wide series 2→200、异常 0→10、冲突 0→3；xlsx12 series 1→19、表 0→12、组间比较 0→11、冲突 0→1；matlab series 0→4；paper 论文 0→3、gap 0→1、冲突 0→2。
- **自测中抓出并修复**（提交前）：宽表因 time 列被误判为非宽表（改 `non_time_keys` 判定）；MATLAB 范围向量被当测量值判跳变（加 `role=range` 跳过）；坏 xlsx 缺口文案丢失原因；`scan_files` 把 `case.json` 当数据文件；`except Exception` 捕不到 argparse 的 `SystemExit`（7 脚本改 `except (..., SystemExit)`）；0 可配对区组时 `mean_paired_diff=None` 触发校验误报（四脚本协同）；paper 的 sample 被当组间因子出 28 对无意义比较（改后 0 对）；xlsx12 嵌套区组 11 对全落 0 区组（改后写明嵌套并聚合原因）；iris 单 seed 被当强聚集（新增 `dim_levels` 并跳过恒定维）。

**对评分维度的落点**：

- 实际效果（40）：六类真实输入形态（宽表/xlsx 多 sheet/`.m`/PDF/论文+数据表/坏文件）均能解析或如实登记缺口；五段 + 三块全部机械产出且逐条回指；异常/饱和/重复偏离/组间配对/冲突均有阈值与依据；12 条机检对成品 PASS 12/12。
- 使用增益（25）：同一输入 7 条命令替代人工读表、找异常、排原因、写复核清单与方案；两臂对照实测完整臂比仅均值基线多出异常、组间、复核、风险、确认项与 +2~+3 条机检通过，delta 逐项可复算。
- 创新增益（15）：宽表逐列 / xlsx 逐 sheet / `.m` 范围与矩阵 / PDF facts 的零依赖解析；分组对比「因子只取设计维、区组须交叉、嵌套如实退化」的判定；恒定维不计入聚集；无区组比较按 (因子,对,口径) 跨序列聚合；12 条机检中的阈值两段一致性与 n=1 强制声明。
- 可靠体验（10）：退出码恒 0（含畸形调用与坏文件），第 0 步落骨架，缺报告时如实 FAIL，缺口/冲突同步写入 uncertainties，SKILL 命令块可直接照抄。
- 生态贡献（10）：README 生态十项 + 9 条实测自检命令；`rules.md` 判定口径与异常处置表；`example-case.json/example-result.json` 合成示例；`ablate_compare.py` 可对任意同构输入复现两臂 delta；`verify_check.py` 的 12 条校验可独立复核他人 result。

**诚实边界**：以上均为本地合成夹具实测数字，不是平台白板成绩；消融为同输入机制消融而非平台对照；`examples/` 为合成虚构示意，不预置正式答案；不做显著性检验（只给配对胜场、丢一敏感性与 z 值）、不 OCR、不解 .mat 二进制与旧 `.xls`；阈值是保守默认，不冒充 Grubbs/ISO 标准。

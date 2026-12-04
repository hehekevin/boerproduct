---
name: bio-sample-count-errorbar
description: Aggregate biological samples and plot with error bars following the given experimental design. Reads raw.csv and design.json (groups, independent-subject id, technical-replicate id, pairing, error-bar type, linear/log scale), first aggregates technical replicates to the independent-subject level, handles pairing by removing subjects missing any condition, and computes the mean and error bar per the rules (arithmetic mean for linear, geometric mean for log). Emits figure.svg, a 600-dpi figure.png, an English caption.txt, and result.json. Use when the task asks to plot biological sample counts and error bars from raw data and a design spec.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，status=partial）。
2. **技术重复先聚合到个体**：技术重复先聚合到独立个体层级，再算样本数 n。技术重复≠独立样本。
3. **配对正确剔除**：配对设计中缺少任一条件的个体整体剔除。
4. **口径严格**：线性口径=算术均值；对数口径=几何均值（log10 聚合再反 log）。误差线类型按 design.json。
5. **图注一致**：caption.txt 描述的样本数、统计口径与图中散点/均值/误差线完全一致。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定 raw.csv + design.json，完成**样本汇总 + 统计作图 + 英文图注**。
- 脚本调用（平台约定）：`python3 make_plot.py <raw.csv> <design.json> <输出目录>`
- 输入：raw.csv + design.json（组别/独立个体/技术重复/配对/误差线类型/线性对数口径）。
- 工作区：`/app/work`；产物：`/app/output/`（figure.svg + figure.png 600dpi + caption.txt + result.json）。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name make_plot.py` 动态定位。

## 六步流程

### Step 0 — 读契约落骨架（1 次响应，必做）
读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架。

### Step 1 — 读设计说明（1 次响应，必做）
读 design.json 明确：组别、独立个体标识列、技术重复标识列、配对关系、误差线类型、线性/对数口径。

### Step 2 — 聚合与统计（1 次脚本，必做）
```bash
python3 <skills>/scripts/make_plot.py <raw.csv> <design.json> /app/work/plot_pass1
```
脚本按规则聚合技术重复→个体层级、配对剔除、算均值与误差线，产出 plot_result.json。

### Step 3 — 核对口径（1 次响应，必做）
读 plot_result.json 核对：技术重复是否先聚合、n 是否正确、配对剔除是否正确、线性/对数口径是否正确、误差线类型是否匹配。

### Step 4 — 生成图稿与图注（1 次脚本，必做）
```bash
python3 <skills>/scripts/make_plot.py <raw.csv> <design.json> /app/output
```
生成 figure.svg + figure.png + caption.txt。核对图注与图一致。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐 output_contract 全字段：case_id、status、figure、caption、stats（n/均值/误差线）、compliance_checks、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 顶层契约字段 + 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "figure":{"svg":"/app/output/figure.svg","png":"/app/output/figure.png"},
    "caption":"/app/output/caption.txt",
    "stats":[{"group":"A","n":5,"mean":1.2,"error":0.3,"error_type":"SD"}],
    "compliance_checks":{"replicate_aggregation":"enforced","pairing":"enforced","scale":"enforced","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 校验器会抓的错（make_plot.py）
1. 无有效数据；2. 脚本异常。

## 异常处置
| 场景 | 处置 |
|---|---|
| 技术重复标识缺失 | 记 exceptions，无法聚合则按单值处理并说明 |
| 配对数据缺失 | 按规则整体剔除，记 exceptions |
| 对数口径出现非正值 | 记 exceptions，非正值无法取 log 标剔除 |
| 预算不足 | 已完成部分保留，未完成标 unchecked，status=partial |

## 已知限制
- 统计规则完全由 design.json 提供，不自行选择分析方法。
- 不额外增加显著性检验（p 值）或推导新科学结论。
- examples/ 为合成示意（虚构），非正式答案。

---
name: local-edit-version-guard
description: Deterministic localized figure editing with continuous version protection. Reads the case's multi-round edit workorders (each round gives base version, target object, exact modification, and protected scope), models the whole figure as named vector object groups, and edits only the target object in each round while every non-target object and the background stay pixel-identical across rounds. Correctly chains consecutive rounds so earlier confirmed edits are fully inherited. Emits each round's edited figure (SVG), a before/after change record, and a result.json satisfying the output_contract. Use when the task asks to modify only a specified part of a figure across multiple rounds without disturbing protected regions or losing earlier confirmed edits.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，暂无法产出填 unknown/[]，status=partial）。
2. **每轮只改指定对象**：每轮只改 target_object 的颜色/形状/材质；protected 范围与非目标对象、背景必须保持原样（逐图元守恒）。
3. **连续轮次正确延续**：第 N 轮基于第 N-1 轮的结果，前几轮已确认修改完整继承，不得丢失、不得被覆盖回原样。
4. **确定性对象重绘，不靠现场生图**：把整图建模为命名对象图元组（<g data-label>），用脚本逐轮只替换目标对象图元、其余逐组保留。沙箱无常驻生图模型，靠脚本确定性产出才可复现、可机械验证「只改指定 + 保护其余 + 版本链延续」。
5. **图稿自检**：对生成的每一版 SVG 图稿本身做取证（保护区逐轮不变、目标区每轮必变、版本链衔接、纯矢量无位图），结果写 compliance_checks。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定原图 + 多轮局部修改工单（每轮：底图版本 + 目标对象 + 修改方式 + 保护范围），完成**局部修改 + 连续版本保护**：只改指定部分、保护其余、连续多轮正确继承。

- 输入：`/input/case.json`（原图 + rounds[]/edits[] + 可选 objects[] 对象结构 + output_contract）、`task.md`、可选替换素材。
- 输出：`/app/output/figure_r1.svg`…`figure_rN.svg`（每轮修改结果）+ result.json（edit_records/final_figure/before_after/compliance_checks）。
- 工作区：`/app/work`；脚本用 `find /skills /app -name local_edit.py` / `audit_local_edit.py` 动态定位（命中 scripts/ 下才采用，避免串包）。
- 预算 64 请求/900 秒；仅标准库（无 PIL/numpy/matplotlib 依赖）。

## 六步流程

### Step 0 — 读契约落骨架（必做）
读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架（status=partial）。

### Step 1 — 逐轮局部修改制图（1 次脚本，必做）
```bash
python3 <skills>/scripts/local_edit.py --case /input/case.json --out /app/output
```
脚本把整图建模为命名对象图元组，逐轮只替换 target_object 的颜色/形状，其余对象与背景逐组保留，并生成 figure_r1.svg…figure_rN.svg + `_edit_records.json`（含每轮 base_version/target_object/modification/protected/change）。打印的各轮摘要照抄进 result.json。

### Step 2 — 核对工单摘要（1 次响应，必做）
检查脚本打印的 rounds/objects/edit_records 与输入一致：轮次数守恒、目标对象命中、保护范围完整、base_version 逐轮衔接。

### Step 3 — 图稿自检（1 次脚本，必做）
```bash
python3 <skills>/scripts/audit_local_edit.py --case /input/case.json --out /app/output \
  --records /app/output/_edit_records.json --aux /app/work/audit.json
```
取证：保护区逐轮不变（protected 对象图元守恒）、目标区每轮必变（target 图元变化）、版本链衔接（base=v0 → vN-1）、纯矢量无位图。FAIL 按 problems 修复→重跑。

### Step 4 — 写 result.json 全字段（必做）
填齐 output_contract 全字段：case_id、status、edit_records（对齐 _edit_records.json）、final_figure、before_after（逐轮前后对照）、compliance_checks（Step 3 结果）、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 关键键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "final_figure":"/app/output/figure_rN.svg",
    "edit_records":[{"round":1,"base_version":"v0","target_object":"细胞A","modification":"颜色改为红色","protected":["细胞B","背景"],"result_figure":"/app/output/figure_r1.svg","change":"细胞A:颜色 #c0392b"}],
    "before_after":"第1轮：细胞A 颜色 灰→红；细胞B/背景 保持原样",
    "compliance_checks":{"target_hit":"enforced","protection_kept":"enforced","version_chain":"enforced","audit":"PASS","no_bitmap":"PASS","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 异常处置
| 场景 | 处置 |
|---|---|
| 原图为位图无法解析 | 以输入的 objects 清单/工单对象名为准重建矢量对象图，不臆造原图不存在的内容 |
| 目标对象不在对象清单 | 记 exceptions，其余轮次照常执行，不臆造对象 |
| 替换素材缺失 | 记 exceptions，只做颜色/形状确定性修改，不凭空恢复不存在的细节 |
| 预算不足 | 已完成轮次保留，未完成标 unchecked，status=partial |

## 已知限制
- 只做指定对象的局部修改（颜色/形状/材质），不恢复原图不存在的实验细节。
- 成组文字与语言版本排版（G04）不属本题范围。
- figure_rN.svg 是「按对象清单确定性重绘」而非「位图逐像素抠图」；原图/位图仅作为内容来源，不在输出中嵌入位图。
- examples/ 为合成示意（虚构），非正式答案。
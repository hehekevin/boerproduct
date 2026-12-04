---
name: local-edit-version-guard
description: Localized figure editing with continuous version protection. Reads the case's multi-round edit workorders (each round specifies the base version, target object, modification, and protected scope), edits only the specified part while keeping everything else intact, and correctly chains consecutive rounds so previously confirmed edits are preserved. Emits the edited image, a before/after comparison with a change log, and a result.json satisfying the output_contract. Use when the task asks to modify only a specified part of a figure across multiple rounds without disturbing protected regions or losing earlier confirmed edits.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，status=partial）。
2. **每轮基于指定底图版本**：每轮修改必须先确认 base_version，绝不用错底图。
3. **只改指定对象，保护其余**：只改 target_object 的颜色/材质/形状/替换素材；protected 范围与非目标对象、背景保持原样。
4. **连续轮次正确延续**：第 N 轮基于第 N-1 轮的结果，前几轮已确认修改必须完整继承，不得丢失。
5. **版本链记录**：每轮记录 base_version + target_object + modification + protected，写 result 的 edit_records。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定原图 + 多轮局部修改工单（每轮：底图版本 + 目标对象 + 修改方式 + 保护范围），完成**局部修改 + 连续版本保护**：只改指定部分，保护其余，连续多轮正确继承。
- 输入：`/input/case.json`（原图 + rounds[]/edits[] + output_contract）、`task.md`、可选替换素材。
- 工作区：`/app/work`；产物：`/app/output/`（修改后图 + 前后对照 + 修改记录 + result.json）。预算 64 请求/900 秒；仅标准库。
- 脚本用 `find /skills /app -name version_guard.py` 动态定位。

## 六步流程

### Step 0 — 读契约抄工单落骨架（1 次脚本，必做）
```bash
python3 <skills>/scripts/version_guard.py build --case /input/case.json --out /app/work/edits.json
```
- 抄 case_id + output_contract 全键，手写 result.json 骨架。
- edits.json = 多轮工单（每轮 base_version/target_object/modification/protected）。

### Step 1 — 梳理多轮工单（1 次响应，必做）
逐轮确认：基于哪版底图、改哪个对象、改成什么（颜色/材质/形状/替换素材）、哪些区域不能动。

### Step 2 — 逐轮执行（每轮 1 次响应，必做）
从第 1 轮开始，每轮：
- 载入正确的底图版本（第 1 轮=原图，之后=上一轮结果）。
- 只修改 target_object，protected 范围与非目标内容保持原样。
- 产出该轮结果图，写 `/app/output/figure_r{n}.png`。

### Step 3 — 记录版本链（每轮 1 次响应，必做）
每轮写 result.edit_records[]：{round, base_version, target_object, modification, protected, result_figure}。前几轮修改结果必须延续，记录里标注「继承自上一轮」。

### Step 4 — 版本校验（1 次脚本，必做）
```bash
python3 <skills>/scripts/version_guard.py check --edits /app/work/edits.json \
  --result /app/output/result.json --out /app/work/edit_check.json
```
校验：底图版本衔接、修改对象命中、保护范围未动。FAIL 按 problems 修复→重跑。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐 output_contract 全字段：case_id、status、edit_records、final_figure、before_after（前后对照说明）、compliance_checks（Step 4 结果）、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 顶层契约字段 + 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "final_figure":"/app/output/figure_rN.png",
    "edit_records":[{"round":1,"base_version":"v0","target_object":"对象A","modification":"换颜色为红色","protected":["对象B","背景"],"result_figure":"/app/output/figure_r1.png"}],
    "before_after":"第1轮：对象A 颜色 蓝→红；对象B 与背景保持原样",
    "compliance_checks":{"base_version":"enforced","target_object":"enforced","protected_scope":"enforced","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 校验器会抓的错（version_guard.py check）
1. 底图版本错误；2. 修改对象错误；3. 保护范围被改动；4. 交付缺少修改记录。

## 异常处置
| 场景 | 处置 |
|---|---|
| 底图版本缺失 | 以输入指明的版本为准，无法确定则记 exceptions，不臆测 |
| 替换素材缺失 | 记 exceptions，不凭空恢复不存在的细节 |
| 生图失败 | 保留已完成的轮次，标 partial，exceptions 记失败轮次 |
| 预算不足 | 已完成轮次保留，未完成标 unchecked，status=partial |

## 已知限制
- 只做指定对象的局部修改，不恢复原图不存在的实验细节。
- 成组文字与语言版本排版（G04）不属本题范围。
- 图片为生图模型产物。
- examples/ 为合成示意（虚构），非正式答案。

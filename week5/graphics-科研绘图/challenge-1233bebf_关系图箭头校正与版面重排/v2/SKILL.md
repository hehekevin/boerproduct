---
name: relation-diagram-fix-relayout
description: Fix arrow connections and re-layout a relationship diagram (flowchart / framework / mechanism schematic). Reads the case's node list and correct relation list (source-to-target direction and meaning are given by the input), deterministically redraws a corrected vector figure (SVG) with correct arrow directions and a target layout (horizontal or vertical), and audits the resulting figure itself. Preserves all nodes, labels and relations — never deletes content. Emits the corrected figure (SVG, editable and directly usable), a change note, and a result.json satisfying the output_contract. Use when the task asks to fix arrows and re-layout an existing relationship figure while keeping the scientific relations intact.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，暂无法产出填 unknown/[]，status=partial）。
2. **正确关系以输入为准**：节点与关系的正确连接、箭头方向、含义**全部由输入给出**，Skill 只做照抄与落实，不发现新关系、不判断新结论。
3. **内容守恒**：重排不得删除任何节点、标签或关系。节点数、边数、每个标签文字必须与输入一致。
4. **确定性重绘，不靠现场生图**：用脚本按输入关系清单**直接重绘正确的矢量图**（figure.svg），箭头方向严格 source→target，文字为真实可编辑 <text>。沙箱无常驻生图模型，靠脚本确定性产出才可复现、可机械验证。
5. **图稿自检**：对生成的 SVG 图稿本身做审计（箭头方向/标签完整/无位图/纯矢量），结果写 compliance_checks。
6. **失败也交付**：任何中断仍写 result.json。脚本退出码恒 0，判据看 verdict。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定一张已有关系图（图片）+ 节点与关系清单（正确连接、箭头方向、含义由输入给）+ 目标版面要求，完成**箭头校正 + 版面重排**。修正连错/画反的箭头，横竖版切换时重排节点避免遮挡，完整保留全部科学关系。

- 输入：`/input/case.json`（原图 + nodes[] + edges[]/relations[] + 目标版面 + output_contract）、`task.md`、可能的 artifacts/ 素材。
- 输出：`/app/output/figure.svg`（重绘矢量图，可直接使用）+ result.json（含 nodes/edges/change_note/compliance_checks）。
- 工作区：`/app/work`；脚本用 `find /skills /app -name fix_relations.py` 与 `audit_relations.py` 动态定位（命中 scripts/ 下才采用，避免串包）。
- 预算 64 请求/900 秒；仅标准库。

## 六步流程

### Step 0 — 读契约落骨架（必做）
读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架（status=partial）。

### Step 1 — 提取正确关系清单（1 次脚本，必做）
```bash
python3 <skills>/scripts/fix_relations.py --case /input/case.json --out /app/output
```
脚本自动从 case.json 提取 nodes[]/edges[]/relations[] + 目标版面，重绘 figure.svg 到 /app/output，并输出节点/边/版面摘要（打印 JSON）。

### Step 2 — 核对摘要（1 次响应，必做）
检查脚本打印的 node_ids / edge_pairs / orientation 与输入一致：节点数守恒、边数守恒、方向对、版面符合目标。

### Step 3 — 图稿自检（1 次脚本，必做）
```bash
python3 <skills>/scripts/audit_relations.py --case /input/case.json --svg /app/output/figure.svg --out /app/work/audit.json
```
审计箭头数量、标签完整、无位图、矢量可编辑。FAIL 按 problems 修复→重跑。

### Step 4 — 写 result.json 全字段（必做）
填齐 output_contract 全字段：case_id、status、delivered_figure（/app/output/figure.svg）、nodes、edges（source→target + direction + fixed）、change_note（改了哪些箭头/重排说明）、compliance_checks（Step 3 结果）、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 关键键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "delivered_figure":"/app/output/figure.svg",
    "nodes":[{"id":"N1","label":"…"}],
    "edges":[{"source":"N1","target":"N2","direction":"激活","fixed":true}],
    "change_note":"按输入正确关系重绘为竖版，箭头方向 N1→N2→N3",
    "compliance_checks":{"node_conservation":"enforced","edge_direction":"enforced","arrow_audit":"PASS","no_bitmap":"PASS","checks":[]}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 异常处置
| 场景 | 处置 |
|---|---|
| 原图无法解析 | 以输入的节点/关系清单为准重建，不臆造看不清的内容 |
| 关系清单缺失 | 记 exceptions，不做关系推理，status=partial |
| 部分节点/边缺 source/target | 记 exceptions，能重绘的节点/边照常重绘 |
| 预算不足 | 已产出 figure.svg 即满足交付，status 如实 |

## 已知限制
- 正确关系完全由输入提供，不发现新机制、不判断新结论。
- 重排不得靠删除节点/标签/关系腾空间。
- figure.svg 是重绘矢量图（非原图像素级修改）；原图仅作为内容来源，不在输出中嵌入位图。
- examples/ 为合成示意（虚构），非正式答案。
# 关系图箭头校正与版面重排 Skill（G02）

从已有关系图 + 输入的正确关系清单，**确定性重绘**一版箭头正确、版面符合目标的矢量图。

## 用途
按输入 nodes[]（节点）+ edges[]（source→target + 方向含义）+ 目标版面，用脚本直接重绘箭头方向正确、节点/标签完整、排版清楚的 figure.svg（真矢量、可编辑、可直接使用）。不靠 agent 现场生图（沙箱无常驻生图模型），保证可复现、可机械验证。

## 脚本调用
```bash
# 重绘（自动提取关系清单并生成 figure.svg）
python3 scripts/fix_relations.py --case /input/case.json --out /app/output
# 图稿自检（箭头方向/标签完整/无位图/矢量可编辑）
python3 scripts/audit_relations.py --case /input/case.json --svg /app/output/figure.svg --out /app/work/audit.json
```

## 输入 / 输出
- 输入：case.json（原图 + nodes[] + edges[] + target_layout + output_contract）
- 输出：figure.svg（重绘矢量图）+ result.json（nodes/edges/change_note/compliance_checks）

## 脚本
- `scripts/fix_relations.py`：提取关系清单 → 拓扑分层布局（横版/竖版）→ 重绘 SVG（节点 rect+text、边 line+箭头 marker、方向严格 source→target）。
- `scripts/audit_relations.py`：解析生成的 SVG，机械校验箭头数量、标签完整、无位图、纯矢量。
- `selftest/selftest.py`：最小闭环自检（fix → audit 全 PASS）。

## 依赖
仅 Python 标准库（无第三方依赖，见 requirements.txt）。

## 最小自检
```bash
python3 selftest/selftest.py   # 期望输出 SELFTEST: ALL PASS
```
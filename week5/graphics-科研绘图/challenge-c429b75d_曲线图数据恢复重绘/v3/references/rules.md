# 规则

## 四问对应
1. **系列区分与坐标标定**：轴框自动检测（低饱和墨水分离 + 双档阈值覆盖竖棒被遮挡）或 meta.plot_box；横轴线性，纵轴 linear / log / proportional；像素→数值逐点反转记录。
2. **数据合理反映原图**：按系列颜色做颜色距离分割（阈值自适应抗锯齿，bar 走 JPEG 漂移宽容）；折线取列中位、竖棒取列顶；data.csv 表头固定 `series,x,y`。
3. **重绘图与原图对应**：轴范围/刻度（nice_ticks）/轴名/系列颜色/图例按 meta 重绘。
4. **真正可编辑**：SVG 数据对象为 `<polyline>`/`<rect>` 真矢量、文字为 `<text>`——**绝不含 `<image>`/base64 位图**。

## 限制
- JPEG 仅支持 baseline（progressive 明确报告并降级）。
- 恢复值为图上可辨认数据的估读，不等于原始测量记录。
- 零第三方依赖（无 PIL/numpy/matplotlib），沙箱内直接运行。

## 维护 v3.0（2026-12）· xingyao
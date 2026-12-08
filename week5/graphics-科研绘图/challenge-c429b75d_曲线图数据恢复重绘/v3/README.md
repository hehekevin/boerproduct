# 曲线图片的数据恢复与可编辑重绘 Skill（S05 · v3）

从曲线图片（PNG/JPG）恢复可辨认数据，重绘为可编辑矢量图。

## 用途
按 meta.json 做像素→数值标定（横轴线性；纵轴线性/对数 log/按框高比例 proportional），按颜色自动分离系列，从真实图片提取数据写 data.csv，重绘可编辑 figure.svg（真实矢量，禁嵌位图）。

## 脚本调用（平台约定）
```bash
python3 digitize.py <图片> <meta.json> <输出目录>
```

## 输入 / 输出
- 输入：PNG/JPG 曲线图（折线/竖棒）+ meta.json（坐标刻度/轴类型/轴名/系列名/颜色/图表类型）
- 输出：`data.csv`（表头 `series,x,y`）+ `figure.svg`（可编辑矢量）+ `result.json`（平台统一约定）

## 脚本
- `scripts/digitize.py`：唯一入口脚本，单次完成「读 meta 建标定 → 坐标框检测 → 颜色分割 → 连通域过滤 → line/bar 提取 → 像素转数值 → 写三件套」。
- `scripts/pngkit.py`：纯标准库 PNG 解码（RGBA/16bit/调色板/Adam7 全形态）。
- `scripts/jpegkit.py`：纯标准库 baseline JPEG 解码（progressive 抛错降级）。
- `scripts/svgkit.py`：纯标准库 SVG builder + nice_ticks 刻度。
- 依赖：**零第三方依赖**（无 PIL/numpy/matplotlib），任何失败降级为空轨迹，退出码恒 0。

## meta.json 字段（两种写法均兼容）
```json
{
  "title": "示例",
  "axes": {"x": {"min": 0, "max": 100, "scale": "linear", "label": "Time (s)"},
            "y": {"min": 0.1, "max": 10, "scale": "log", "label": "Intensity"}},
  "series": [{"name": "A", "color": "#e07b39", "type": "line"},
             {"name": "B", "color": "#1f4e79", "type": "bar"}]
}
```
`plot_box` 可选（`{x0,y0,x1,y1}` 像素轴框），缺省自动检测。scale 取值：`linear` / `log`（或 log10/logarithmic）/ `proportional`。

## 最小调用示例
```bash
python3 scripts/digitize.py 输入曲线图.png meta.json /app/output
```
`examples/` 仅含输入格式示意（meta.json），不含正式答案或预置结果。
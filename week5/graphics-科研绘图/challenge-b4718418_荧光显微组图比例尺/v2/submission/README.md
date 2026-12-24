# 荧光显微多通道组图与比例尺（challenge-b4718418 · v2）

给定 `figure.json` 与 16 位多页灰度 TIFF（含 OME-XML 或同名 JSON 元数据），按通道名对应图像页、按发射波长排序列、跨样品统一显示范围、伪彩与 Merge 合成、按物理像素尺寸画比例尺，产出 `figure.svg`、`figure.pdf`、`figure.png`（300 dpi）与 `figure_info.json`。

## 文件

| 文件 | 作用 |
|---|---|
| `SKILL.md` | Skill 入口：调用方式、元数据解析、显示/合成/比例尺规则、gid 规范、限制 |
| `make_figure.py` | 唯一主脚本；评测器直接执行 `python -X utf8 make_figure.py <输入目录> <输出目录>` |
| `SUBMISSION.md` | 好任务 / 好作品 / 好效果 |
| `examples/public_example/` | 公开示例的文本输入（`figure.json`、`sirna.json`）与真实输出 `figure_info.json` |
| `examples/demo_synthetic/` | 用 `examples/make_demo_inputs.py` 生成的合成 192×192 两样品两通道演示的真实输出（`figure.svg`、`figure_info.json`） |
| `examples/make_demo_inputs.py` | 合成演示输入的生成脚本（numpy + Pillow） |
| `examples/README.md` | 示例说明（示意，非正式答案） |
| `GITHUB_URL.txt` / `worklog.md` | 归档地址与开发留档 |

## 快速开始

```sh
# 合成演示（无需公开数据）
python3 examples/make_demo_inputs.py /tmp/demo_in
python3 make_figure.py /tmp/demo_in /tmp/demo_out
ls /tmp/demo_out   # figure.svg  figure.pdf  figure.png  figure_info.json
```

依赖：Python 3 + matplotlib / numpy / Pillow（不使用 tifffile、scikit-image）。

## 处理口径（与题面 §6 契约一致）

1. 元数据：先读 TIFF tag 270 的 OME-XML（`PhysicalSizeX`/`PhysicalSizeXUnit`/`SignificantBits`/`Channel@Name,EmissionWavelength`），否则读同名 JSON（键名大小写不敏感）；单位 nm/µm/um 换算为 µm。
2. 多页 TIFF 用 `PIL.Image.open` + `seek(i)` 读成 float 数组；按**通道名**匹配各样品页（页序可不同），列按**发射波长升序**。
3. 每通道跨全部样品池化最小/最大作为统一线性显示范围（`fig.vmin/vmax`），写入 `figure_info.json`。
4. 伪彩：<490 蓝 / 490–560 绿 / 560–640 品红 / ≥640 灰白；≥2 通道才画 `Merge`（归一化伪彩相加后截断）。
5. 比例尺：按各样品自身像素尺寸，长度 1/2/5×10ⁿ 且占图宽 8%–40%；黑底白芯条，可见长度误差 <1%；标注 `µm`/`nm`（禁用 `um`）。
6. 排版：`svg.fonttype='none'`、Arial、文字 6–8 pt、不出画布不重叠、图像不裁剪不旋转、宽高比误差 <1%；gid：`img-i-k`、`merge-i`、`chlabel-k`、`chlabel-merge`、`name-i`、`scalebar-i`、`scalelabel-i`。

## 版本说明

- v1（0 分）：纯标准库、无 `gid`、PNG 占位、未按契约输出 `figure_info.json`。
- v2：按 §6 契约用 matplotlib/numpy/Pillow 重写；`svg.fonttype='none'`；gid 全量；PDF/PNG 300 dpi；`figure_info.json` 字段与图上显示范围一致；比例尺与嵌入分辨率按契约；失败也写出占位产物且退出码恒 0。

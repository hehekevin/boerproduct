# examples（示意，非正式答案）

## public_example/
公开资料包 `输入/示例/` 中**文本类**文件的副本与真实输出：
- `figure.json`：公开示例组图配置（17.1 cm，Control / siRNA 两个样品）。
- `sirna.json`：`sirna.tif` 的同名 JSON 元数据（SizeX 512、PhysicalSizeX 0.108、12 bit、DAPI 461 / Alexa Fluor 488 519 / Alexa Fluor 568 603）。
- `figure_info.json`：本包 `make_figure.py` 在公开示例（`ctrl.ome.tif` + `sirna.tif` + `sirna.json`）上的真实输出：
  两样品均 `pixel_size_um=0.108`、`bit_depth=12`；通道显示范围 DAPI 43–1861、Alexa Fluor 488 42–2192、Alexa Fluor 568 31–2923（各通道跨样品池化最小/最大值）。

公开示例的两张 TIFF（各约 1.5 MB）为二进制文件，按「提交包只收文本类文件」规定未放入包内；其完整输出（SVG 2.09 MB / PDF 1.2 MB / PNG 1.8 MB）亦超出单文件 500 KB 限制未入包。

## demo_synthetic/（可复现的小尺寸演示）
`make_demo_inputs.py` 生成的合成输入（192×192，两样品两通道，非真实显微图像）跑出的真实产物：
- `figure.svg`：235.28 × 158.32 pt（8.3 cm），gid `img-1-1..2`/`img-2-1..2`/`merge-1..2`/`chlabel-1..2`/`chlabel-merge`/`name-1..2`/`scalebar-1..2`/`scalelabel-1..2`，文本 `DAPI / GFP / Merge / Control / siRNA / 5 µm / 10 µm`，字号 6.2/7 pt。
- `figure_info.json`：Control 0.16 µm 12 bit、siRNA 0.32 µm 14 bit；DAPI 13–1847、GFP 2–639。

复现命令：

```sh
python3 examples/make_demo_inputs.py /tmp/demo_in
python3 make_figure.py /tmp/demo_in /tmp/demo_out
```

`figure.pdf` 与 `figure.png` 为二进制，未入包；本地运行即生成。

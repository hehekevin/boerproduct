# examples（示意，非正式答案）

## input/
公开资料包 `输入/example/` 的文本副本：
- `raw.csv`：1231 B 原始长表（`plate,treatment,mouse,well,IL6_pg_mL`，3 组 × 6 只小鼠 × 3 孔技术重复）。
- `design.json`：对应的作图设计（`groups=[Vehicle, LPS, LPS + Dex]`，`error_bar=SEM`，`scale=linear`，`width_cm=8.3`，`unit_name=mice`）。

## output/
用本包 `make_plot.py` 对上述输入实际跑出的产物（仅文本类入包）：
- `figure.svg`：235.28 × 169.51 pt（8.3 × 5.98 cm），gid `pts-1..3` / `mean-1..3` / `err-1..3`，全部文字 7 pt。
- `caption.txt`：英文图注（mean ± SEM；n = 6, 6, 6 mice；technical replicates 聚合；unpaired）。

`figure.png`（600 dpi）是二进制图片，按提交包「只收文本类文件」的规定未放入包内；本地运行即生成。

复现命令：

```sh
python3 make_plot.py examples/input/raw.csv examples/input/design.json /tmp/out
```

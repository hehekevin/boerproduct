# examples（示意，非正式答案）

## input/
- `example_request.json`：公开资料包 `输入/example_request.json` 的文本副本（3.27 mg、cycles [1,2,5,10,50,100]、discharge 基准第 1 圈、discharge/charge CE、8.3 cm）。
- `example_first10cycles.csv`：公开 `example.csv`（17,608 行、883 KB，超单文件 500 KB 上限）的**前 10 圈子集**（1,768 行、83,852 B），列结构完全相同：`Record ID,Cycle ID,Step ID,Step Type,Time(s),Voltage(V),Current(mA),Capacity(mAh)`，每圈 Rest → CC_Chg → Rest → CC_DChg → Rest，容量每个工步从 0 重计。
- `example_first10cycles_request.json`：配合子集的请求（`cycles=[1,2,5,10]`，其余字段同公开请求）。

## output/
- `figure.svg`：本包 `plot_cycles.py` 对上述 10 圈子集的实际输出（38,406 B，宽 8.3 cm；gid `chg-1/2/5/10`、`dchg-1/2/5/10`、`cyclabel-1/2/5/10`、`retention` 10 点、`ce` 10 点）。

## 完整公开示例
完整 `example.csv` + `example_request.json` 的真实输出放在脚本同级 `../示例出图/figure.svg`（69,675 B，100 圈；`retention` 与 `ce` 各 100 点）。

复现命令：

```sh
python3 plot_cycles.py examples/input/example_first10cycles.csv \
  examples/input/example_first10cycles_request.json /tmp/out
```

`figure.png` 为可选预览，未入包；本地运行即生成。

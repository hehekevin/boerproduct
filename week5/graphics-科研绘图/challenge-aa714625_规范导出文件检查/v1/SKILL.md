---
name: artwork-export-preflight
description: Export a scientific figure to spec and preflight-check the actual generated file. Reads the requirements JSON (file_name, format, physical size, resolution, color mode, compression, fonts, transparency, line width, size limit) and a plotting script that exposes make_figure(), exports the figure as TIFF/PDF/EPS per the file_name, then measures the real file attributes and writes a preflight.json with required/measured/pass per item and an all_pass summary. The preflight only reports actually measured facts; never claims a tool compatibility check that was not actually run. Use when the task asks to export artwork to spec and preflight the real output file.
---

## 强制执行协议（最高优先级，冲突时以本节为准）
1. **第 0 步先落骨架**：读完 `/input/case.json` 第一个动作写 `/app/output/result.json` 骨架（case_id + output_contract 全字段，status=partial）。
2. **按配置导出**：严格按 file_name 指定的名称与格式（TIFF/PDF/EPS）导出，物理尺寸/分辨率/颜色模式/压缩/字体/透明度/线宽按配置。
3. **调用给定作图脚本**：调用平台随案例提供的作图脚本.py 的 make_figure()，不重新设计科研内容。
4. **preflight 真实实测**：preflight.json 的 measured 必须来自对真实生成文件的读取；没有实际运行某个软件测试，绝不在报告声称"已验证该软件兼容"。
5. **不谎称恢复细节**：对栅格化输出，不得把改 dpi 标签或插值放大谎称为"恢复原生高分辨率细节"。
6. **失败也交付**：任何中断仍写 result.json 与 preflight.json。脚本退出码恒 0。
7. **预算保护**：模型请求超 44 次或 700 秒即停止，用现有结果收尾。

## 定位与约定
锁定子场景：给定技术要求 JSON + 作图脚本.py，按规范导出科研图稿并逐项检查真实文件。
- 脚本调用（平台约定）：`python3 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`
- 输入：要求.json（file_name/格式/物理尺寸/分辨率/颜色模式/压缩/字体/透明度/线宽/大小限制）+ 作图脚本.py（make_figure()）。
- 工作区：`/app/work`；产物：`/app/output/`（导出文件 + preflight.json + result.json）。预算 64 请求/900 秒。
- 脚本用 `find /skills /app -name export_artwork.py` 动态定位。

## 六步流程

### Step 0 — 读契约落骨架（1 次响应，必做）
读 case.json 抄 case_id + output_contract 全键，手写 result.json 骨架。

### Step 1 — 读技术要求（1 次响应，必做）
读要求.json 明确：file_name/格式/物理尺寸/分辨率/颜色模式/压缩/字体/透明度/线宽/大小限制。

### Step 2 — 调用作图脚本并导出（1 次脚本，必做）
```bash
python3 <skills>/scripts/export_artwork.py <要求.json> <作图脚本.py> /app/work/export_pass1
```
加载 make_figure() 导出目标文件，产出初步 preflight.json。

### Step 3 — 逐项检查文件（1-2 次响应，必做）
读 preflight.json 核对：格式/物理尺寸/分辨率/颜色模式/压缩/线宽/文件大小是否符合配置。不满足的项调整导出参数后重跑。

### Step 4 — 最终导出与预检（1 次脚本，必做）
```bash
python3 <skills>/scripts/export_artwork.py <要求.json> <作图脚本.py> /app/output
```
生成最终导出文件 + preflight.json（required/measured/pass/all_pass）。

### Step 5 — 写 result.json 全字段并交付（1 次响应，必做）
填齐 output_contract 全字段：case_id、status、exported_file、preflight、compliance_checks、exceptions、uncertainties。status 如实。

## 输出 schema（result.json 顶层契约字段 + 核心键）
```json
{
  "case_id":"…","status":"answered|partial|input_error",
  "result":{
    "exported_file":"/app/output/figure.tiff",
    "preflight":{"all_pass":true,"checks":[{"item":"dpi","required":300,"measured":300,"pass":true}]},
    "compliance_checks":{"format":"enforced","size":"enforced","resolution":"enforced","checks":[]},
    "run_status":{"state":"success","reason":null}
  },
  "uncertainties":{"summary":"…"},"changelog":[]
}
```

## 校验器会抓的错（export_artwork.py）
1. 要求.json 缺失/无法解析；2. 作图脚本无法加载；3. 脚本异常。

## 异常处置
| 场景 | 处置 |
|---|---|
| 无 matplotlib | 记 exceptions，preflight 标"未导出"，不谎称成功 |
| 作图脚本加载失败 | 记 exceptions，status=partial |
| 某指标不满足 | preflight 如实标 pass=false，不谎报 |
| 预算不足 | 已完成检查保留，未检查项标 unchecked，status=partial |

## 已知限制
- 从已有作图脚本进入，不新增数据分析、不重设计科研内容。
- preflight 只报告真实实测，不谎称已验证软件兼容。
- 不谎称恢复原生高分辨率细节。
- examples/ 为合成示意（虚构），非正式答案。

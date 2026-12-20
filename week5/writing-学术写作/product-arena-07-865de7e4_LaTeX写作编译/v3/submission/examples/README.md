# 示例目录（示意，非正式结果）

本目录是一组**最小可运行示例**，全部内容为示意的 LaTeX 片段与演示日志，**不是平台正式测试案例，也不是任何正式答案**；平台正式的 3 个固定案例由评测方提供，Skill 运行时读取 `/input/case.json` 与对应材料，不读取本目录。

| 文件 | 作用 |
|---|---|
| `example-case.json` | 输入契约示意：`case_id`、`output_contract.required_fields`（9 键）、status 取值语义 |
| `main.tex` | 洁净夹具：英文 article 文档，pdflatex 友好；含 1 个 equation、1 个 theorem、1 个 booktabs figure/table，6 个 label 全部被引用，1 个 bibitem 被引用 |
| `main.log.txt` | 洁净日志示意（0 error、0 未定义引用、无需重编译；为演示用摘录，不是一次真实编译的完整日志）。以 `.txt` 承载是因为平台格式预检只接受白名单文本扩展名，`.log` 会被拒 |
| `result.json` | 结构化结果示意：9 个契约字段 + 脚本回写的 `verification_auto` 与 `gain_evidence`（`status=partial`，因为日志是示意摘录而非真实编译） |

## 复现命令（在提交包根目录 `submission/` 执行）

```bash
python3 scripts/latex_audit.py --tex examples/main.tex --log examples/main.log.txt \
  --result examples/result.json --case examples/example-case.json --json
python3 scripts/gain_probe.py --json
```

实测结果：审计器 `verdict=pass`、`checks 11/11`、5 个闸门 `enforced`、`labels 6 / refs 6 / tables 1 / floats 1`；增益探针 `verdict=pass`、污染注入 19/19（完整臂）对 15/19（`--ablate all` 消融臂）、边界 13/13。

## 在真实案例上怎么用

1. 把 `example-case.json` 换成平台 `/input/case.json`，把 `main.tex`/`main.log.txt` 换成 `/app/output/` 下真实产物路径（真实编译产出的日志名为 `main.log`；审计器自动发现 `.log` 与 `.log.txt` 两种写法）。
2. `result.json` 的 `status`、`task_summary`、`sources`、`changes`、`uncertainties`、`diagnostics` 按实际填写；`verification_auto`/`gain_evidence` 只由脚本 `--emit-into` 回写，不手写。
3. `example-case.json` 中的 `output_contract` 若与正式 case 不同，以正式 `/input/case.json` 为准（审计器从其中读取 `required_fields` 与 `case_id`）。
4. 真实环境有 TeX 时，日志由 `latexmk -xelatex main.tex`（中文）或 `latexmk -pdf main.tex`（英文）产生，放 `/app/output/main.log`，审计器会自动读取（或 `--log` 显式指定）；没有 `.log` 时 C10 记 pending、`verdict` 最高为 `partial`，`status` 写 `degraded_static_check`。

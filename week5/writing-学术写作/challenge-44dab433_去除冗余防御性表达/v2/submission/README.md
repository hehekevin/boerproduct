# 去除稿件中的冗余防御性表达 Skill（v2）

删去多余退让，留下必要限定。清理讨论成稿中的无据疑虑、先立再否、空泛退让，保留事实/数据/阴性结果/真实限制/后续建议。

## 目标用户与验收
- 目标用户：需要让讨论更可读、又不丢失科学边界的科研作者/编辑。
- 验收标准：①三类多余表达（无据疑虑/先立再否/空泛退让）处理到位，②必要限定（非随机设计/阴性结果/报告限制/数据比较/后续建议）保留准确，③完整修订稿 + 每处主要改动可复核（location/original/revised/reason/material_basis），④保真核对 verdict 非 fail。

## 依赖与安装
- Python 3.12 标准库，零第三方依赖，无网络要求。
- 脚本：`scripts/build_skeleton.py`、`defensive_scan.py`、`fidelity_check.py`、`clean_check.py`、`gain_probe.py`。

## 输入输出
- 输入：`/input/case.json` + `/input/materials/`（研究记录、完整原稿、编辑要求）。
- 输出：`/app/output/result.json`（case_id + result.text 完整修订稿 + result.changes 改动说明 + evidence + status + uncertainties）。

## 快速上手
```bash
python3 scripts/build_skeleton.py --case /input/case.json --materials /input/materials --out /app/output --work /app/work
python3 scripts/defensive_scan.py --materials /input/materials --case /input/case.json --out /app/work
# ... 模型按 defensive_report.json 定位清单改写 result.json ...
python3 scripts/fidelity_check.py --result /app/output/result.json --out /app/work/fidelity_report.json
python3 scripts/clean_check.py --result /app/output/result.json --case /input/case.json --emit-into
```

## 最小自检清单（逐条实测 exit 0）
```bash
python3 scripts/defensive_scan.py --materials examples/materials --case examples/case.json --out /tmp/selfcheck44
python3 scripts/fidelity_check.py --result examples/example-result.json --out /tmp/selfcheck44/fid.json
python3 scripts/clean_check.py --result examples/example-result.json --case examples/case.json
python3 scripts/gain_probe.py --materials examples/materials --case examples/case.json --out /tmp/selfcheck44
```

## 常见问题（FAQ）
- **脚本会误删必要限定吗？** 不会。defensive_scan 把 necessary（N1设计边界/N2阴性/N3限制/N4数据比较/N5后续建议）单独标记，模型只改 redundant 部分，mixed 段只改冗余部分。
- **不按否定词数/删除字数计分？** 是。口径按语义角色，删多少、剩多少否定词不影响判断。

## 限制
- 判定依赖规则表；跨领域新术语需扩展。
- 语义质量取决于执行模型；确定性脚本只做定位与保真核对。

## 失败处理
- 脚本异常降级为可用空报告，退出码恒 0，不终止任务；模型回退纯语义处理。

## 复用
- 同类 writing 任务（讨论起草/防御性表达预防 b54a152b）可复用 fidelity_check.py 与 defensive_scan.py 的规则表，换 mode 即可。

## 版本
- v2（2026-12）：新增确定性定位引擎 + fidelity 保真核对 + 增益闭环；补 SUBMISSION.md。

## 版权与来源
- 规则表吸收开源 defensive_scan 思路（grok/dafeiyu 脚本），修复必要限定三元组解包 bug，改为通用文本输入；纯标准库自研。
# 讨论起草中的冗余防御性表达预防 Skill（v2）

把研究发现写清楚，从讨论初稿开始。起草时就分清研究事实、待核实问题和未来建议，写出主张有据、边界清楚的讨论正文。

## 目标用户与验收
- 目标用户：需要从研究记录+提纲起草讨论初稿、又担心"假设被写成缺陷/发现被写含糊"的科研作者。
- 验收标准：①发现写清楚（结论+适用条件可从正文直读）②限定有依据（设计边界/阴性结果/真实限制保留，不把未报告信息写成缺陷）③正文可直接继续编辑。

## 依赖与安装
- Python 3.12 标准库，零第三方依赖，无网络要求。
- 脚本：`outline_triage.py`（提纲来源识别）、`defensive_scan.py`（冗余/必要定位，支持起草后扫 result.draft 兜底）、`fidelity_check.py`（草稿 vs 材料事实核对）、`build_skeleton.py`、`draft_check.py`、`gain_probe.py`。

## 输入输出
- 输入：`/input/case.json` + `/input/materials/`（研究记录、来源状态明确的提纲、文体范围要求）。
- 输出：`/app/output/result.json`（case_id + result.draft 完整正文 + evidence + status + uncertainties）。

## 快速上手
```bash
python3 scripts/build_skeleton.py --case /input/case.json --materials /input/materials --out /app/output --work /app/work
python3 scripts/outline_triage.py --materials /input/materials --out /app/work
# ... 模型按 /app/work/triage_report.json 对齐来源后起草 result.json ...
python3 scripts/fidelity_check.py --result /app/output/result.json --materials /input/materials --case /input/case.json --out /app/work
python3 scripts/defensive_scan.py --result /app/output/result.json --out /app/work
python3 scripts/draft_check.py --result /app/output/result.json --case /input/case.json --emit-into
```

## 最小自检清单（逐条实测 exit 0）
```bash
python3 scripts/outline_triage.py --materials examples/materials --out /tmp/selfcheck54
python3 scripts/build_skeleton.py --case examples/case.json --materials examples/materials --out /tmp/selfcheck54/out --work /tmp/selfcheck54/work
python3 scripts/fidelity_check.py --result examples/example-result.json --materials examples/materials --case examples/case.json --out /tmp/selfcheck54
python3 scripts/defensive_scan.py --result examples/example-result.json --out /tmp/selfcheck54
python3 scripts/draft_check.py --result examples/example-result.json --case examples/case.json
python3 scripts/gain_probe.py --materials examples/materials --case examples/case.json --out /tmp/selfcheck54
```

## 常见问题（FAQ）
- **待核实问题会被误写成缺陷吗？** 不会。outline_triage 把 to_verify 单列，起草规则强制写"尚待核实"。
- **空转套话会自动过滤吗？** draft_check 用黑名单空转套话，出现即判 FAIL。
- **正文会虚构数据吗？** fidelity_check 比对正文与材料的数值集合，材料未提供的数值标为「疑虚构」。

## 限制
- 判定依赖规则表；跨领域新术语需扩展。
- 语义起草质量取决于执行模型；确定性脚本只做来源识别与提出校验。

## 失败处理
- 脚本异常降级为可用空报告，退出码恒 0，不终止任务；模型回退纯语义处理。

## 复用
- 与姊妹题「去除冗余防御性表达」（44dab433）共享 defensive_scan.py + fidelity_check.py；本 Skill 侧重点是「起草预防」的 outline_triage + draft_check 空转/无据缺陷防护。

## 版本
- v2（2026-12）：新增提纲来源识别引擎 + 空转黑名单/无据缺陷防护 + 增益闭环；补 SUBMISSION.md。

## 版权与来源
- 规则表融合 grok/dafeiyu defensive_scan 思路，纯标准库自研。
# 边界识别与任务切换 Skill

多轮科研写作对话中，每轮先识别「动作/对象/版本/范围」再动手，守住授权范围。

## 用途
防止把上一轮任务规则带进本轮（如清稿规则误用到翻译）、防止用错版本、防止越界改写。

## 核心纪律
- 每轮先识别四要素（action/object/version/scope）再执行。
- 忠实翻译/摘录：否定句、限定、判断原样保留，绝不清理。
- 对象/用途未指定时先澄清，不猜。

## 输入/输出
- 输入：本轮请求 + 附件 + 对话历史（同案例保留，案例间清空）
- 输出：本轮主响应 + result.json（含 action/object/scope 识别）

## 脚本
- scripts/boundary_check.py：四要素识别完整 + action 枚举合法 + 统一字段。

## 最小调用示例
```bash
python3 scripts/boundary_check.py --result examples/example-result.json --case examples/example-case.json
```
examples/ 为合成示意（虚构），非正式答案。

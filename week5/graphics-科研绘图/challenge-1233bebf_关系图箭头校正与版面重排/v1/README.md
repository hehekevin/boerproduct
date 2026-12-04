# 关系图箭头校正与版面重排 Skill（G02）

修正已有关系图中连错/画反的箭头，并按目标版面重排节点，完整保留科学关系。

## 用途
指导 Agent 调用生图模型，按输入给出的正确关系清单修正箭头方向与连接端点，横竖版切换时重排节点避免遮挡，产出清晰可用的关系图。

## 输入
- /input/case.json：原图 + nodes[] + edges[]/relations[]（正确方向由输入给）+ 目标版面 + output_contract

## 输出
- /app/output/figure.png：修改后的关系图
- /app/output/result.json：含 delivered_figure + nodes + edges + change_note + 校验结果

## 核心纪律
- 正确关系完全以输入为准，不发现新关系、不判断新结论。
- 内容守恒：不删除节点/标签/关系来腾空间。
- 箭头方向逐条核对（relation_check.py 机械校验）。

## 脚本
- scripts/relation_check.py：关系清单构建 + 节点守恒/边方向机械校验。

## 最小调用示例
```bash
python3 scripts/relation_check.py build --case examples/example-case.json --out /tmp/relations.json
python3 scripts/relation_check.py check --relations /tmp/relations.json --result examples/example-result.json --out /tmp/check.json
```
examples/ 为合成示意（虚构），非正式答案。

# 智能决策分层架构

## 目标
保持一个测试执行 Skill，将 Agent 编排、测试执行、证据记录、智能判断和恢复建议分开维护。分层是职责边界，不代表新增多个 Skill，也不意味着恢复动作已自动化。

## 架构
```text
SKILL.md（统一入口与 Agent 编排）
  ├─ 测试执行层：Web UI / API / 项目 runner
  ├─ 证据记录层：execution_records / events.jsonl / lifecycle / evidence
  ├─ 智能决策层：perception -> analysis -> policy -> pipeline
  └─ 恢复建议层：输出可审阅计划，不执行浏览器/API/Shell/业务写操作
```

## 模块职责
| 层 | 实现 | 职责 | 不负责 |
|---|---|---|---|
| Agent 编排 | `SKILL.md` | 流程、授权边界、层间协调 | 不承载全部规则细节 |
| 测试执行 | 现有 UI/API 工具与 runner | 按原用例执行并观察 | 不伪造业务结论 |
| 证据记录 | `execution_records.py`、`execution_state.py` | 校验计划、事件、生命周期和证据 | 不判断产品根因 |
| 感知 | `intelligent_decision_layers/perception.py` | 校验并归一化事实 | 不推断根因 |
| 分析 | `intelligent_decision_layers/analysis.py` | 根因假设、证据关联、竞争解释 | 不授权操作 |
| 决策 | `intelligent_decision_layers/policy.py` | 输出七种保守动作建议 | 不执行动作 |
| 流程 | `intelligent_decision_layers/pipeline.py` | 组合感知、分析、决策 | 不绕过契约 |
| 恢复建议 | `intelligent_decision_layers/recovery.py` | 输出下一步、核验项和禁止事项 | 不自动重试、对账或修复 |
| 兼容入口 | `intelligent_decision.py` | 保持旧导入路径 | 不复制实现 |

## 调用方式
```python
from intelligent_decision_layers import evaluate
from intelligent_decision_layers.recovery import build_recovery_plan
result = evaluate(validated_snapshot)
plan = build_recovery_plan(result)
```
真实运行优先经 `intelligent_decision_adapter.py` 读取已校验的 manifest、assessment、events 和 lifecycle；不要绕过来源与计划校验，把未经验证的自由文本直接送入引擎。

## 安全不变量
- 原始用例及预期是唯一测试依据，不补造、不改写。
- PASS/FAIL 只来自有效业务观察，不来自工具调用或恢复成功。
- 未知写入先 RECONCILE，不盲目重放。
- RETRY_ONCE 必须有明确 FAIL、根因直接证据、副作用未发生或幂等依据，且此前未重试。
- `execute_automatically` 固定为 false；STOP/HUMAN_REVIEW/BLOCK 不得被恢复层降级。
- 任何层都不能扩大授权范围。

## 验证
```powershell
python -m unittest discover -s scripts -p 'test_intelligent_decision*.py' -v
```
合成测试验证代码契约，不等同于 Codex/Claude Code 行为评测或真实业务根因准确率验证。

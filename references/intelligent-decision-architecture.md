# 智能决策分层架构

## Decision provenance, ambiguity, and measurement

The production adapter requires a validated lifecycle ledger alongside the event journal. Event presence is not proof of `OBSERVATION_RECORDED`; missing lifecycle provenance fails closed. Manual retests should carry an explicit non-negative `recovery_retry_count` when known. For legacy records, attempt-based accounting remains conservative and may consume the retry budget even when an attempt was manual.

When analysis reports `multiple_competing_hypotheses`, the policy selects `HUMAN_REVIEW` before considering network/tooling/locator retry paths. Shared artifacts do not become independent evidence merely because they are attributed to different sources.

Use `python scripts/benchmark_intelligent_decision.py` for a repeatable local latency and context-size baseline. It reports P50/P95 Python pipeline latency, input characters/bytes, and a clearly labelled chars/4 estimate. It does not measure actual model calls or tokens; those values must be injected from host-runtime usage metadata. Do not set hard performance gates until representative baseline runs are collected on controlled environments.

## 决策质量验证矩阵

`scripts/test_intelligent_decision_quality.py` 使用明确标注的合成策略场景验证决策契约，覆盖竞争根因、证据冲突、无证据瞬态信号、重复 artifact、独立来源、人工复测与自动恢复重试预算、未知写入结果、授权失败、环境阻塞和 PASS 生命周期。该矩阵验证的是策略边界，不是生产根因识别准确率；只有引入人工标注且可追溯的真实故障样本，才能报告 precision/recall、错误重试率或人工复核率。

性能基准采用预热后的多规模负载（默认 1/8/32/128 个信号），分别报告 P50/P95、输入字符/字节和粗略 Token 代理。CI 结果仅作趋势观察，不在共享 runner 上设置未经校准的绝对性能门禁。比较版本时必须保持 Python 版本、runner、迭代数、预热次数和负载规模一致。

## 目标
保持一个测试执行 Skill，将 Agent 编排、测试执行、证据记录、智能判断和恢复建议分开维护。分层是职责边界，不代表新增多个 Skill，也不意味着恢复动作已自动化。性能是架构约束：正常场景优先走短路径，复杂分析按需触发，不为“智能”默认增加全量扫描或多轮推理。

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
| 流程 | `intelligent_decision_layers/pipeline.py` | 组合感知、分析、决策；每阶段在可信流水线内只运行一次 | 不绕过外部输入契约 |
| 恢复建议 | `intelligent_decision_layers/recovery.py` | 输出下一步、核验项和禁止事项 | 不自动重试、对账或修复 |
| 兼容入口 | `intelligent_decision.py` | 保持旧导入路径 | 不复制实现 |

## 性能设计

### 快速路径
- 决策引擎仅对已通过感知层完整校验、无诊断信号、授权/依赖/用例完整性均有效的 PASS 跳过根因分析；感知校验与决策策略仍执行。PASS 携带任何诊断信号时必须走完整分析，避免漏掉授权或环境风险。
- 适配器对目标事件和生命周期记录单次扫描并 fail-closed 检查重复项；事件证据先统一解析、去重，再供顶层 evidence 与事件信号共同引用，避免相对/绝对路径别名造成关联校验失败或虚增证据来源。
- **执行编排的 FAST PATH**：普通步骤完成原始预期校验并记录有效 PASS 后，直接继续原计划；不启动决策适配器、不追加模型调用、不重复采集或读取证据。智能决策仅用于 FAIL、BLOCK、NOT RUN/中断、OUTCOME_UNKNOWN、证据冲突或需要恢复判断的步骤。
- **决策引擎内部的 FAST PATH**：一旦确需调用引擎，正常路径按“感知一次 → 分析一次 → 决策一次”执行；流水线内部传递刚生成的规范对象，不重复归一化或重复分析。
- 对外暴露的 `decide(observation, analysis)` 仍完整重新校验规范化 observation 和 analysis，拒绝伪造、篡改、跨 attempt 或过期分析结果。
- 已有明确事实可由确定性规则处理时，不追加模型分析；只有证据不足、根因竞争或高风险异常才要求 Agent 补充深度调查。不得对每个正常步骤默认调用额外模型、多轮推理或全量日志扫描。
- 感知只读取当前 run/case/step/attempt 必需的字段与证据引用；优先复用已校验数据和增量证据，不重复读取、解析同一份日志或截图。
- 并行仅用于互不依赖且只读的采集/分析；共享运行记录、准备数据及有副作用操作遵守单写入者与顺序约束。

### 延迟预算与度量
以下是首版工程目标，不是已测得的性能承诺；应在固定 CI runner、固定 Python 版本及代表性合成负载下采集基线，再按 P50/P95/P99 持续比较：
- 纯 Python 决策流水线（不含浏览器、网络、模型调用）：P95 ≤ 1 秒。
- FAST/正常路径相对未启用决策的额外耗时：目标 ≤ 5%；必须通过同环境 A/B 基准测量，不得用估算值宣称达标。
- 性能回归同时记录输入信号数、证据引用数、假设数、执行阶段耗时和总耗时，避免只比较单一总时间。
- 首轮先使用结构性性能门禁（阶段调用次数、重复解析/扫描检查）；绝对耗时门禁待 CI 基线稳定后启用，避免共享 runner 抖动导致误报。
- 超时应停止继续扩展分析并输出当前已验证事实与缺失项；不得跳过授权、证据归属、生命周期或未知写入对账检查来“降级提速”。

### Token 预算与上下文压缩
- Token 与 wall-clock 延迟并列为运行成本指标；优化目标是相同用例、相同证据和相同安全结论下减少无效上下文与重复模型调用，而不是简单缩短输入导致信息丢失。
- FAST：正常/明确状态优先走确定性 Python 规则与已验证观察；不额外调用深度根因推理。STANDARD：异常时只提供当前 case/step/attempt 的相关事实、证据索引和必要片段。DEEP：仅在证据冲突、竞争假设或高风险未决问题时展开更多材料，并要求新增证据能改变或验证判断。
- 采用渐进式上下文：先给紧凑摘要与证据引用；按假设逐项读取相关日志窗口、DOM 区域或截图；避免重复附带整份日志、整页 DOM、重复图片和整段历史对话。摘要必须保留来源和原始证据定位，不能替代原始证据。
- 对多个步骤做批量推理只适用于互相独立、上下文可分离的只读判断；每条结论仍绑定 case_id/step/attempt。跨步骤依赖、状态变化和业务写操作不得为节省 Token 合并成一个不可区分的判断。
- 复用缓存只限相同 run、case、step、attempt、计划摘要和未变化证据版本；任何状态/计划/attempt 变化都使相关判断失效。缓存不能覆盖重新观察、生命周期校验或未知写入对账。
- 默认输出紧凑决策对象和必要解释；仅在用户要求、审计需要或复杂异常时展开完整推理材料。保留证据引用、风险、缺口和禁止事项，不能省略安全依据。
- 度量字段：模型调用数、实际输入/输出 Token（可获得时）、Token 估算及其方法标识、上下文字符/字节规模、分析级别、阶段延迟、最终动作和证据数量。无法获取平台 Token 计数时标记 unavailable/estimated，不伪造精确数字。
- 先建立固定合成/代表性用例集的 Token 与延迟基线，再设置相对门禁（平均值、P95、调用数）；门禁必须同时断言业务决策、证据关联和安全不变量未退化。尚无基线时不设未经测量的绝对 Token 上限或节省百分比。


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

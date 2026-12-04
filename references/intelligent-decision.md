# 智能决策层：感知、分析与决策

## 目标与边界

智能决策层位于 Agent 的业务理解与现有执行工具之间，回答三个问题：

1. **感知（Perception）**：当前实际发生了什么？只收集状态、观察、信号和证据，不先猜根因。
2. **分析（Analysis）**：哪些根因假设能解释观察？证据是否充分？是否存在相互竞争的解释？
3. **决策（Decision）**：下一步最安全、最有依据的动作是什么？输出建议和前置核验，不直接执行操作。

该层不替代原始测试用例、assessment、events.jsonl 或 execution-state.json。原始用例及预期始终是唯一测试依据。决策层不得改写用例、放宽断言、伪造 PASS、绕过权限或自动重放未知结果的写请求。

## 架构

```text
原始用例 + 当前页面/API/环境 + 生命周期台账 + 观察事件 + 证据
                              |
                              v
                    1. 感知 Perception
             状态归一化 / 信号提取 / 证据关联
                              |
                              v
                     2. 分析 Analysis
          根因假设 / 证据强度 / 竞争解释 / 缺失证据
                              |
                              v
                     3. 决策 Decision
       继续 / 对账 / 一次受控重试 / 阻塞 / 调查 / 人工复核 / 停止
                              |
                              v
                Agent 按权限执行并重新感知
                              |
                              +----------> 闭环
```

## 一、感知输入

每次决策以单个 run、case、step、attempt 为最小上下文，至少包括：

- **执行上下文**：run_id、case_id、step、attempt、lifecycle_state。
- **业务观察**：事件状态 PASS/FAIL/BLOCK/NOT RUN；不得用工具调用成功代替业务观察。
- **运行信号**：信号类别、严重级别、来源和原始描述。
- **证据引用**：截图、请求/响应摘要、日志、页面状态、对象 ID 等可追溯引用。
- **副作用状态**：applied / not_applied / unknown / not_applicable。
- **安全上下文**：授权是否有效、依赖是否就绪、原始用例是否保持不变。
- **恢复上下文**：本步骤已尝试次数、操作是否明确幂等。

信号分类：product_defect、test_data、environment、network、api_contract、ui_locator、assertion_ambiguity、tooling、authorization、unknown。每条信号可携带自己的 evidence 引用，且必须属于本次 observation 的证据集合；其他假设的证据不能给当前根因“加分”。感知阶段只陈述事实；“超时”是观察，不等同于“请求未成功”。

## 二、分析输出

分析层按类别形成可解释的根因假设，输出：

- diagnosis：主导类别、证据不足或多个竞争假设。
- hypotheses：类别、启发式置信度、证据来源、独立证据来源、支持信号和证据引用。
- evidence_gaps：仍需采集的证据。

置信度是用于排序的可解释启发式分数，不是统计概率，也不能单独作为执行授权。证据强度按每个假设自身关联的证据引用计算；只有绑定具体证据的来源才参与独立性计分，未绑定证据的来源仅作为待核实信号展示；不同来源若仅引用同一份证据，也不能冒充独立证据，只有各自提供未被其他来源共同引用的证据时才增加来源独立性分数。没有与网络/工具/UI 根因直接关联证据时，不允许建议重试。多个解释接近时应保留歧义，不强行选一个根因。

建议优先采集的差异证据：

| 假设 | 需要核实的证据 |
| --- | --- |
| 产品缺陷 | 原始预期、实际业务状态、独立查询结果 |
| 测试数据 | 对象是否存在、唯一键/关联关系、数据前置条件 |
| 环境/网络 | 服务健康、请求关联 ID、超时前后服务端状态 |
| API 契约 | 请求参数、响应结构、业务码、后续状态 |
| UI 定位 | 当前 DOM/可访问性树、元素属性、页面版本 |
| 断言口径 | 原始用例文字、需求来源、可验证的业务定义 |
| 工具问题 | 工具返回、调用参数、会话/浏览器状态 |
| 授权问题 | 当前用户授权、角色、目标环境与操作范围 |

## 三、决策策略

| 条件 | 建议动作 | 安全要求 |
| --- | --- | --- |
| 授权异常或用例完整性不明 | STOP | 停止后续动作，人工核查 |
| 写入结果未知/生命周期处于核实中 | RECONCILE | 先查权威状态，不得盲目重试 |
| 数据或环境依赖不满足 | BLOCK | 补齐依赖后重新感知 |
| 已观察到 PASS | CONTINUE | 按原计划继续，不扩大测试范围 |
| 有产品缺陷证据 | HUMAN_REVIEW | 保留 FAIL，不自动修复或改预期 |
| 瞬态/工具/UI 定位故障，事件明确为 FAIL，根因信号关联到本次证据，副作用已确认未发生或操作明确幂等，且未重试 | RETRY_ONCE | 仅建议一次；重试后重新观察原预期 |
| 根因不明、断言模糊或证据不足 | INVESTIGATE / HUMAN_REVIEW | 继续取证，不做猜测性恢复 |

决策入口会重新校验规范化 observation，并要求传入的 analysis 与该 observation 的确定性分析结果完全一致；跨 attempt 的旧分析、手工篡改的假设或不规范观察均拒绝进入策略分支。决策输出只是建议，不是操作授权。当前实现中的 `execute_automatically` 固定为 false。Agent 必须使用现有生命周期与事件记录流程执行获准动作，并对结果重新感知。PASS/FAIL 只能来自有效业务观察，决策结果不能更改业务结论。

## 四、按需触发与分析升级

- 普通步骤：按原始用例完成必要校验并记录 PASS，直接继续；不调用智能决策适配器，不额外调用模型。
- 异常步骤：FAIL、BLOCK、NOT RUN/中断、结果未知、证据冲突或恢复前置条件不清楚时，才调用决策引擎。
- 已有明确状态和证据时优先使用现有事实及确定性规则；仅当证据不足、多个根因竞争或风险较高时升级分析深度。
- 升级前必须指出要补充的具体证据，以及该证据可能改变的判断；没有新证据价值时不重复分析。
- 无论走哪条路径，都不得跳过原始预期校验、生命周期记录、授权检查或未知写入对账。

## 五、分层实现与使用

当前实现按 [智能决策分层架构](intelligent-decision-architecture.md) 组织。`scripts/intelligent_decision.py` 保留兼容入口；具体实现位于 `scripts/intelligent_decision_layers/` 的 perception、analysis、policy、pipeline 模块。`recovery.py` 只生成恢复建议，不执行任何业务动作；执行记录和证据校验仍由既有记录模块与适配器承担。

旧调用 `from intelligent_decision import evaluate` 保持兼容；新代码可调用：

```python
from intelligent_decision_layers import evaluate
from intelligent_decision_layers.recovery import build_recovery_plan
result = evaluate(validated_snapshot)
plan = build_recovery_plan(result)
```

## 六、实现与使用

纯 Python 规则引擎位于 `scripts/intelligent_decision.py`；`scripts/intelligent_decision_adapter.py` 将现有的 manifest、assessment、events.jsonl 与 execution-state 台账接入决策层。适配器复用 `execution_records` 的来源、计划、事件和证据校验，不写入或修复任何运行记录；只读取指定的 case/step/attempt。

```python
from intelligent_decision import evaluate

result = evaluate({
    "run_id": "run-001",
    "case_id": "TC-001",
    "step": 1,
    "attempt": 1,
    "lifecycle_state": "OBSERVATION_RECORDED",
    "event_status": "FAIL",
    "signals": [{
        "category": "network",
        "severity": "high",
        "source": "request-log",
        "detail": "request timed out"
    }],
    "evidence": ["evidence/request.log"],
    "operation_effect": "not_applied",
    "retry_count": 0,
    "authorization_valid": True,
    "dependencies_ready": True,
    "original_case_unchanged": True
})
```

输出分为 observation、analysis、decision 三部分；observation 保留 run/case/step/attempt 和 assessment 的 `plan_digest`，可追溯到不可变计划修订。适配器不从自由文本错误描述或 `observation.kind` 猜测根因：`observation.kind` 描述差异观察类型，并不等同于根因；只有明确的事件 category 或有独立证据支持的 `diagnostic_signals` 才形成根因信号。缺少分类时保持 unknown。每条诊断信号的 evidence 引用必须指向本事件证据，并按 events.jsonl 所在目录解析。

适配器将结果事件的 `category` 映射为根因信号；未提供分类时只记为 unknown，不从 `actual` 文本推断。若 Agent 已从独立日志/页面/API 证据中识别出更具体的信号，可在新事件中附加：

```json
{
  "evidence": ["evidence/request.log"],
  "operation_effect": "not_applied",
  "diagnostic_signals": [
    {
      "category": "network",
      "severity": "high",
      "source": "api-response-log",
      "detail": "请求超时，且关联请求记录显示未提交",
      "evidence": ["evidence/request.log"]
    }
  ]
}
```

`operation_effect` 只接受 `applied / not_applied / unknown / not_applicable`；写操作的失败结果必须有核验依据，不能因超时就填写 `not_applied`。直接调用规则引擎时，未明确提供依赖状态默认视为未就绪；FAIL 未明确提供副作用状态默认视为 unknown。PASS/FAIL 事件必须对应 OBSERVATION_RECORDED 生命周期；BLOCK/NOT RUN 必须与对应终态匹配。这些字段是本次事件的事实/证据描述，不是自动执行授权。

从真实运行记录生成决策建议（需显式确认授权和依赖状态；未传入时默认 fail-closed）：

```powershell
python scripts/intelligent_decision_adapter.py --manifest work/manifest.json --assessment work/assessment.json --events work/events.jsonl --lifecycle work/execution-state.json --case-id TC-001 --step 1 --attempt 1 --authorization-valid --dependencies-ready
```

`--authorization-valid` 与 `--dependencies-ready` 是本次调用者的显式确认，不会从“存在事件”或“计划允许执行”推断授权/依赖已满足。失败事件若未明确标注 `operation_effect`，适配器按 unknown 处理，先建议 RECONCILE，避免把写入失败误当作未产生副作用。事件与生命周期状态未完成对账、或 `plan_digest` 不一致时拒绝生成决策。适配器只打印建议，不执行重试、对账、阻塞解除或其他业务操作。未知写入仍必须走既有 `resume/reconcile` 和权威状态核验流程。

运行回归：

```powershell
python -m unittest discover -s scripts -p 'test_intelligent_decision*.py' -v
```

## 七、迭代路线

- **阶段 1（实现已完成，回归待执行）**：固定输入/输出契约、可解释规则、保守决策和合成回归用例。
- **阶段 2（适配器已落地，行为评测待完成）**：将已校验的事件和生命周期台账映射为统一信号；决策输出绑定 run/attempt/plan digest；通过合成测试验证映射和安全边界。仍需 Codex/Claude Code 行为场景验证 Agent 是否正确采集证据。
- **阶段 3**：积累经人工确认的根因与处理结果，建立可检索的案例库；相似案例只作为分析证据，不直接授权自动操作。
- **阶段 4**：有足够高质量标注数据后，评估统计/机器学习模型用于根因排序；模型输出必须经过规则安全门，且与规则基线做离线对比。

阶段 3/4 不属于当前实现。没有标注数据和离线评估前，不宣称具备持续学习或深度学习能力。

<div align="center">
  <h1>Test Case Executor Assistant</h1>
  <h3>From Test Cases to Verifiable Execution Evidence</h3>
  <p><strong>面向 AI Agent 的智能测试用例执行 Skill</strong></p>
  <p>理解项目与测试目标，合理选择 Web UI / API 验证层，执行已有用例并交付可审阅、可追溯的测试报告。</p>

  <p>
    <img src="https://img.shields.io/badge/Skill-v1.4.0-2563EB" alt="Skill version 1.4.0">
    <img src="https://img.shields.io/badge/Agent-Codex%20%7C%20Claude%20Code-475569" alt="Codex and Claude Code">
    <img src="https://img.shields.io/badge/Execution-Web%20UI%20%7C%20API-0F766E" alt="Web UI and API">
    <img src="https://img.shields.io/badge/Reports-HTML%20%7C%20Markdown%20%7C%20JSON-217346" alt="Execution reports">
  </p>
</div>

<p align="center">
  不只是运行测试：从<strong>项目理解 → 执行适配 → 数据准备 → 分层验证 → 智能决策 → 质量报告</strong>，形成可追溯的测试执行闭环。
</p>

---

## 能做什么

<table>
  <tr>
    <td width="50%">🧭 <strong>项目理解与执行适配</strong><br><sub>识别项目入口、角色、依赖、授权范围及适合的验证方式</sub></td>
    <td width="50%">🧪 <strong>Web UI / API 执行</strong><br><sub>按用例目标选择 UI、API 或必要的组合验证</sub></td>
  </tr>
  <tr>
    <td>🗃️ <strong>测试数据准备</strong><br><sub>优先复用项目能力，按场景查找、创建、验证并记录数据</sub></td>
    <td>🧠 <strong>智能决策与恢复建议</strong><br><sub>感知执行状态、分析根因、给出可审阅的下一步建议</sub></td>
  </tr>
  <tr>
    <td>🔎 <strong>证据与执行追溯</strong><br><sub>记录原始预期、实际观察、证据、执行尝试及计划版本</sub></td>
    <td>📊 <strong>质量报告与结果回填</strong><br><sub>生成 HTML、Markdown、JSON 报告及 Excel 回填副本</sub></td>
  </tr>
</table>

## 核心特点

| 能力 | 带来的价值 |
|---|---|
| **按目标选择验证层** | 页面交互由 UI 验证，接口契约和后端规则由 API 验证；仅在需要跨层证据时组合执行，不机械重复。 |
| **感知 → 分析 → 决策** | 从已校验的执行记录和证据识别当前状态，分析根因并给出有依据的下一步建议。 |
| **安全恢复与未知结果对账** | 写入结果未知时先核实，不盲目重试；重试必须满足副作用与幂等性约束。 |
| **执行过程与业务结论分离** | 生命周期台账描述执行状态，业务 PASS / FAIL 以实际观察和原始预期为准。 |
| **证据绑定与可追溯** | 记录绑定 run、case、step、attempt 和 plan digest，避免跨步骤或跨计划误用证据。 |
| **按需分析，控制成本** | 正常路径优先确定性判断；仅在异常、证据不足或根因竞争时扩大分析范围。 |

## 工作流程

1. **接入用例**：读取 Excel、JSON 或 Markdown，保留原用例编号、标题、步骤和预期。
2. **熟悉项目并评估**：核实项目入口、角色、数据依赖、接口契约和授权边界，形成逐步骤执行计划。
3. **准备数据**：优先复用项目已有能力；必要时创建数据并核实对象状态与关系。
4. **执行与记录**：按计划使用 UI / API 通道，逐步核对原始预期并保存证据；失败、阻塞和未执行均如实保留。
5. **感知、分析与决策**：针对失败、阻塞、结果未知或中断状态，分析证据并决定继续、对账、调查、阻塞或人工复核。
6. **回看与续跑**：检查可恢复的未测范围；未知写入结果先查询，不盲目重复提交。
7. **评审与交付**：生成质量报告，说明执行覆盖、证据限制、未测原因、风险和建议复测范围。

## 支持范围

| 项目 | 支持内容 |
|---|---|
| 输入 | Excel、`cases.json`、Markdown、简单 JSON / 宽表 |
| 执行层 | Web UI、API、必要时 UI + API 组合 |
| 浏览器 | 优先使用当前环境可用的 Playwright MCP / Playwright 工具 |
| API | 优先复用项目客户端；也可使用 Playwright APIRequestContext 或合适 HTTP 客户端 |
| 输出 | HTML、Markdown、JSON、Excel 回填副本或待应用计划 |
| Agent | Codex；Claude Code 通过共享根目录 SKILL 使用相同规范 |

推荐配合 [testcase-design-assistant 测试用例设计助手](https://github.com/QAFlowStudio/testcase-design-assistant) 使用。其九列逐步骤 Excel 和 `cases.json` 可作为本执行助手的输入，实现从用例设计到用例执行的衔接。

## 怎么使用

**不需要记命令或手动拆分流程。** 安装 Skill 后，将已有测试用例和目标项目交给 AI Agent，描述执行目标即可。

| 任务 | 示例指令 |
|---|---|
| 执行用例 | 「请执行这份测试用例，先熟悉项目并评估每个步骤适合的验证层。」 |
| 回归测试 | 「按原用例执行回归，保留失败历史和证据，输出测试报告。」 |
| 失败分析 | 「分析本次执行失败的原因，给出有证据支持的下一步建议，不要自动修改业务数据。」 |
| 中断续跑 | 「核对上次执行记录和未知结果，生成安全续跑建议后继续可执行范围。」 |
| 结果评审 | 「评审执行报告，重点检查未测范围、证据充分性和剩余风险。」 |

支持 **Codex** 和 **Claude Code**。安装与宿主配置由 AI Agent 按对应运行环境处理。

### Codex

将仓库克隆到 Codex skills 目录：

```powershell
$skillsDirectory = Join-Path $env:USERPROFILE '.codex\\skills'
git clone https://github.com/QAFlowStudio/testcase-executor-assistant.git (Join-Path $skillsDirectory 'testcase-executor-assistant')
```

然后在任务中调用：

```text
请使用 $testcase-executor-assistant 执行所附测试用例。
先熟悉项目并评估每个步骤适合的验证层。
仅在已授权系统和角色范围内操作；准备数据后核实实际状态。
逐步执行并记录证据，保留未测项和失败历史。
交付 HTML 报告、Excel 回填资料、数据清单及剩余风险。
```

### Claude Code

将仓库放在 Claude Code 可访问的位置，并使用仓库提供的入口：

`.claude/skills/testcase-executor-assistant/SKILL.md`

该入口要求先读取仓库根目录的 `SKILL.md`。根目录文件是 Codex 与 Claude Code 共用的规范来源。

## 能力边界

<table>
  <tr>
    <th width="50%">✅ 可以完成</th>
    <th width="50%">⛔ 不负责 / 不会擅自做</th>
  </tr>
  <tr>
    <td>理解项目、分析执行适配、准备授权范围内的测试数据</td>
    <td>不把登录成功或能够访问某系统视为已获得操作授权</td>
  </tr>
  <tr>
    <td>通过 Web UI / API 执行已有用例并核对原始预期</td>
    <td>不擅自改写用例、放宽预期或用接口绕过必须验证的页面交互</td>
  </tr>
  <tr>
    <td>分析失败、对账未知结果、生成恢复和续跑建议</td>
    <td>智能决策只提供建议，不自动执行重试、对账或业务修复</td>
  </tr>
  <tr>
    <td>记录证据、执行历史、未测范围并生成质量报告</td>
    <td>不伪造 PASS；工具自测通过不代表真实业务质量已验证</td>
  </tr>
  <tr>
    <td>输出 Excel 回填副本及待应用计划</td>
    <td>不覆盖原始用例文件，不擅自提交工单、发送消息或修改代码</td>
  </tr>
</table>

通过率只描述已判定范围。评估测试质量时，还必须结合未测项、断言依据、证据充分性和剩余风险；报告不自动代表发布准入结论。

## 了解更多

- [Agent 执行规范](SKILL.md)：每次任务的核心流程、边界和判定规则。
- [项目熟悉与复用](references/project-onboarding.md)：首次接入与项目知识沉淀。
- [执行适配分析](references/execution-suitability.md)：UI / API 选择、阻塞与移交。
- [数据准备](references/data-preparation.md)：前置数据探索、创建、复用与保留。
- [公共能力契约](references/capability-contract.md)：公共准备能力的输入、输出和验证要求。
- [结果契约](references/results.md)：事件、检查项、证据和计划绑定规则。
- [执行生命周期](references/execution-lifecycle.md)：执行状态机、崩溃后事件对账、未知结果恢复与 attempt 约束。
- [质量报告](references/quality-report.md)：报告结构、质量判断与收尾。
- [行为验证](references/behavior-validation.md)：隔离合成场景、Codex / Claude Code 独立评测和验收标准。
- [智能决策分层架构](references/intelligent-decision-architecture.md)：执行、证据、感知、分析、决策和恢复建议的职责边界。
- [智能决策规则](references/intelligent-decision.md)：感知输入、根因分析、证据置信度与安全决策规则。
- [CHANGELOG](CHANGELOG.md)：正式版本和未发布改进记录。

## 版本与贡献

- README 维护当前产品能力、安装方式和使用入口，不记录逐次提交历史。
- 当前 Skill 元数据版本为 `1.4.0`；未发布的开发改进统一记录在 [CHANGELOG.md](CHANGELOG.md) 的 `Unreleased` 区域。
- 兼容的新能力升次版本，向后兼容的缺陷修复升修订版本；不兼容的架构或契约调整升主版本。
- 正式发布时同步更新 `SKILL.md` 的版本元数据，并在 CHANGELOG 记录新增、变更、修复和不兼容调整。
- 变更共享执行规则时，以根目录 `SKILL.md` 为唯一规范来源，并同步检查 Claude Code 入口是否仍正确引用它。

提交变更请通过 Pull Request，并附上行为变化、测试结果及兼容性说明。

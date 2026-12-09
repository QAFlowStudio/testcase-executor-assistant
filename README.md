<div align="center">
  <h1>Test Case Executor Assistant</h1>
  <hr>
  <h3>From Test Cases to Verified Execution</h3>
  <p><strong>面向 AI Agent 的智能测试执行 Skill</strong></p>
  <p>驱动 AI Agent 执行测试用例，交付可验证、可追溯的执行结果与证据。</p>
  <p>
    <img src="https://img.shields.io/badge/Skill-v1.4.0-2563EB" alt="Skill version 1.4.0">
    <img src="https://img.shields.io/badge/Agent-Codex%20%7C%20Claude%20Code-475569" alt="Codex and Claude Code">
    <img src="https://img.shields.io/badge/Execution-Web%20UI%20%7C%20API-0F766E" alt="Web UI and API">
  </p>
  <p>不只是执行测试用例：从 <strong>项目理解 → 执行规划 → 数据准备 → 分层验证 → 结果分析 → 报告交付</strong>，形成完整的测试执行闭环。</p>
</div>

---

## 项目简介

Test Case Executor Assistant 是一个面向 AI Agent 的测试用例执行 Skill。

它帮助 Agent 理解待测项目、评估用例执行方式、准备测试数据，并通过 Web UI 或 API 执行已有测试用例。执行过程中持续记录实际结果和验证证据，最终生成可审阅、可追溯的测试报告。

**核心目标：让测试执行不止于“跑完用例”，而是形成有依据、可复核的质量结论。**

## 核心能力

| 能力 | 说明 |
|---|---|
| **项目理解与执行适配** | 理解项目入口、角色和依赖，按测试目标选择 Web UI、API 或组合验证。 |
| **测试数据准备** | 探索并复用项目现有能力，按需准备数据并核实实际状态。 |
| **智能感知与决策** | 针对失败、阻塞和未知结果分析执行状态，给出有证据支持的处理建议。 |
| **证据与报告** | 记录执行过程、实际观察和验证证据，输出可追溯的测试报告。 |

## 工作方式

`项目理解 → 执行计划 → 数据准备 → 分层验证 → 结果分析 → 报告交付`

- **按目标选择验证层**：页面交互使用 UI 验证，接口契约和后端规则使用 API 验证，避免机械重复。
- **感知 → 分析 → 决策**：基于执行记录和证据识别状态、分析原因，并提出下一步建议。
- **安全处理异常**：写入结果未知时先对账，不盲目重试；恢复操作遵循副作用与幂等性约束。
- **结果可追溯**：保留原始预期、实际观察、证据和执行历史，明确失败、阻塞及未测范围。

## 快速开始

支持 **Codex** 和 **Claude Code**。安装后，将测试用例和待测项目交给 Agent，并说明执行目标即可。

### Codex

```powershell
$skillsDirectory = Join-Path $env:USERPROFILE '.codex\skills'
git clone https://github.com/QAFlowStudio/testcase-executor-assistant.git (Join-Path $skillsDirectory 'testcase-executor-assistant')
```

调用示例：

```text
请使用 $testcase-executor-assistant 执行这份测试用例。
先熟悉项目并制定执行计划，再按步骤执行、记录证据并生成测试报告。
```

### Claude Code

将仓库放到 Claude Code 可访问的位置，并通过以下入口使用：

`.claude/skills/testcase-executor-assistant/SKILL.md`

该入口会引用仓库根目录的 `SKILL.md`，两种 Agent 共用同一套执行规范。

## 输入与输出

- **输入**：Excel、JSON、Markdown 等已有测试用例。
- **执行方式**：Web UI、API，或按需组合验证。
- **输出**：HTML、Markdown、JSON 测试报告，以及 Excel 回填副本等执行资料。

推荐与 [Test Case Design Assistant](https://github.com/QAFlowStudio/testcase-design-assistant) 配合使用，衔接测试用例设计与执行。

## 能力边界

- 依据已有用例执行，不擅自改写原始用例或放宽预期。
- 仅在明确授权的系统和角色范围内操作。
- 智能决策负责分析并提供建议，不擅自执行重试、业务修复或外部操作。
- 不伪造通过结果；未测范围、证据限制和剩余风险必须如实呈现。

## 文档导航

- [SKILL.md](SKILL.md)：完整执行规范、流程和判定规则。
- [项目接入](references/project-onboarding.md)：项目熟悉与能力复用。
- [执行适配](references/execution-suitability.md)：UI / API 验证方式选择。
- [数据准备](references/data-preparation.md)：测试数据探索、创建与复用。
- [执行与结果契约](references/results.md)：执行记录、检查项与证据规则。
- [执行生命周期](references/execution-lifecycle.md)：状态管理、未知结果对账与续跑。
- [智能决策](references/intelligent-decision.md)：感知、分析、决策与恢复建议。
- [质量报告](references/quality-report.md)：报告结构与质量判断。
- [CHANGELOG](CHANGELOG.md)：版本变更记录。

---

当前 Skill 版本：**1.4.0**。详细规则以仓库根目录的 `SKILL.md` 为准。

<div align="center">
  <h1>Test Case Executor Assistant</h1>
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
| **智能感知与决策** | 通过感知、分析与决策识别异常、形成根因假设，并生成有证据依据的恢复建议。 |
| **证据与质量报告** | 记录执行过程、实际观察和验证证据，输出可追溯的质量报告并呈现未测范围与剩余风险。 |

## 工作方式

`项目理解 → 执行计划 → 数据准备 → 分层验证 → 结果分析 → 报告交付`

- **按目标选择验证层**：页面交互使用 UI 验证，接口契约和后端规则使用 API 验证，避免机械重复。
- **感知 → 分析 → 决策 → 恢复建议**：基于执行记录和证据识别状态、分析可能原因，并生成可审阅的下一步处理方案；不自动执行恢复操作。
- **安全处理异常**：写入结果未知时先对账，不盲目重试；恢复操作遵循副作用与幂等性约束。
- **结果可追溯**：保留原始预期、实际观察、证据和执行历史，明确失败、阻塞及未测范围。

## 执行工作流程

从已有测试用例和项目材料出发，由 AI Agent 完成执行适配、测试执行、异常分析与结果交付。遇到授权、风险或需要人工判断的环节时，按规则暂停或移交。

```mermaid
flowchart TD
    A["测试输入<br/>已有用例 / 项目材料 / 执行目标"] --> B["执行前适配分析<br/>范围识别 · 授权核验 · 依赖评估"]
    B --> C{"执行适配结论"}
    C -->|可执行| D["项目理解与执行规划<br/>选择 Web UI / API / 组合验证"]
    C -->|条件不足| E["BLOCK<br/>说明缺失条件与影响范围"]
    C -->|不适合执行| F["REFER<br/>给出移交对象与验证建议"]
    D --> G["测试数据准备<br/>探索、创建、验证并记录"]
    G --> H["固定执行计划<br/>用例基线 · Manifest · Assessment"]
    H --> I["执行原始测试用例<br/>按计划分层验证"]
    I --> J["记录执行状态与证据<br/>生命周期 · 实际观察 · 证据引用"]
    J --> K{"执行结果"}
    K -->|PASS| L["继续后续用例"]
    K -->|异常 / 未知 / 中断| M["智能决策<br/>感知 → 分析 → 决策"]
    M --> N["处理建议<br/>继续 · 对账 · 阻塞 · 调查 · 人工复核 · 停止"]
    N --> O["按授权处理并重新验证<br/>恢复建议不自动执行"]
    O --> J
    L --> P["质量评审与报告生成"]
    E --> P
    F --> P
    P --> Q["交付执行结果与证据<br/>HTML / Markdown / JSON 报告<br/>Excel 回填计划或执行副本"]
```

## Agent 接入

支持 **Codex** 和 **Claude Code**。AI Agent 按 Skill 规范自主完成项目理解、执行规划、测试执行与结果交付；遇到授权、风险或需要人工判断的环节时，按规则暂停或移交。

- [Codex：Skill 执行规范与入口](SKILL.md)
- [Claude Code：Skill 接入入口](.claude/skills/testcase-executor-assistant/SKILL.md)

## 输入与输出

- **输入**：`.xlsx`、JSON、Markdown 等已有测试用例。
- **执行方式**：Web UI、API，或按需组合验证。
- **输出**：HTML、Markdown、JSON 测试报告，以及 Excel 回填计划或执行副本等执行资料。Excel 是否能直接回填取决于工作簿结构和执行模式。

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
- [API 执行](references/api-execution.md)：API 测试执行与验证规范。
- [Agent 行为评测](references/behavior-validation.md)：Codex 与 Claude Code 的行为验证标准。
- [质量报告](references/quality-report.md)：报告结构与质量判断。
- [CHANGELOG](CHANGELOG.md)：版本变更记录。

---

当前 Skill 版本：**1.4.0**。详细规则以仓库根目录的 `SKILL.md` 为准。

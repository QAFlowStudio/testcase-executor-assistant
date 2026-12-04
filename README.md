# Test Case Executor Assistant

面向 Codex 与 Claude Code 的 AI 测试用例执行助手。它帮助 Agent 理解项目、判断 Web UI/API 验证方式、准备授权范围内的测试数据、执行已有测试用例，并生成可审阅、可追溯的测试报告。

**项目定位：** Agent 负责业务理解、执行决策和结果判断；Python 工具负责用例接入、计划校验、事件记录、证据管理和报告生成。运行辅助脚本不代表业务用例已经执行。

> 当前技能元数据版本：`1.4.0`。当前代码包含下一版本的可靠性改进，尚未作为正式版本发布。版本变更记录见 [CHANGELOG.md](CHANGELOG.md)。

可靠性改进与复现回归已纳入当前代码。完整 Codex/Claude Code 独立行为评测尚未完成，10/10 质量目标仍为 `NOT EVALUATED`；代码合并不等于版本发布或业务验收。

## 核心能力

- **项目理解与执行适配**：结合用例、项目资料和授权范围，判断哪些步骤适合 Web UI、API 或组合验证，哪些需要阻塞或移交。
- **按目标选择验证层**：页面交互通过 UI 验证；接口契约和后端规则通过 API 验证；只有需要跨层证据时才组合执行，不机械地重复跑两层。
- **前置数据准备与复用**：优先使用项目已有客户端和脚本；按场景查找、必要时创建、验证状态与关系，并记录实际对象 ID。
- **证据化执行记录**：保存原用例预期、实际观察、分层证据、执行尝试和计划版本；生命周期 attempt 与计划摘要绑定，支持崩溃对账及安全续跑建议。
- **智能决策层**：从已校验的 manifest、assessment、事件日志和生命周期台账感知真实执行状态；按证据分析根因并给出安全建议，输出绑定 run/attempt/plan digest，不直接执行操作。
- **报告与回填**：生成 HTML、Markdown、JSON 报告及 Excel 回填副本/计划，展示未测范围、阻塞原因、风险和后续动作。
- **跨平台回归**：通过 GitHub Actions 在 Ubuntu/Windows 与 Python 3.10–3.13 上运行合成回归测试。

## 工作流程

1. **接入用例**：读取 Excel、JSON 或 Markdown，保留原用例编号、标题、步骤和预期。
2. **熟悉项目并评估**：核实项目入口、角色、数据依赖、接口契约和授权边界，形成逐步骤执行计划。
3. **准备数据**：优先复用已有能力；新建数据前记录写前意图，执行后核实对象状态与关系。
4. **执行与记录**：按计划使用 UI/API 通道，逐步核对预期并保存证据。失败、阻塞和未执行均保留，不伪造 PASS。
5. **感知、分析与决策**：采集状态和证据，比较根因假设，决定继续、对账、阻塞、调查或人工复核。
6. **回看与续跑**：检查可恢复的未测范围；未知写入结果先查询，不盲目重复提交。
7. **评审与交付**：生成质量评审和报告，说明执行覆盖、证据限制、未测原因、风险与建议复测范围。

## 支持范围

| 项目 | 支持内容 |
| --- | --- |
| 输入 | Excel、`cases.json`、Markdown、简单 JSON/宽表 |
| 执行层 | Web UI、API、必要时 UI + API 组合 |
| 浏览器 | 优先使用当前环境可用的 Playwright MCP/Playwright 工具 |
| API | 优先复用项目客户端；也可使用 Playwright APIRequestContext 或合适 HTTP 客户端 |
| 输出 | HTML、Markdown、JSON、Excel 回填副本或待应用计划 |
| Agent | Codex 优先；Claude Code 通过共享根目录 SKILL 使用相同规范 |

推荐接入 [testcase-design-assistant 测试用例设计助手](https://github.com/QAFlowStudio/testcase-design-assistant)，可从仓库下载设计技能；其九列逐步骤 Excel、`cases.json` 可直接作为本执行助手的输入。

本项目不替代测试人员的发布决策，也不保证自动识别所有需求风险。通过率仅描述已判定范围；必须结合未测项、断言依据和证据充分性评估质量。

## 安装

### Codex

将仓库克隆到 Codex skills 目录：

```powershell
$skillsDirectory = Join-Path $env:USERPROFILE '.codex\skills'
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

## 本地安装与测试

需要 Python 3.10 或更新版本。XLSX 处理需要 `openpyxl`；开发依赖见 `requirements-dev.txt`。

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m unittest discover -s scripts -p 'test_*.py' -v
```

测试使用本地合成数据和隔离 HTTP 服务，不访问真实业务系统。它们验证工具流程和记录契约，不等同于 Agent 对真实产品的判断能力，也不代表真实业务验收已经完成。

## 重要执行约束

- 只操作用户明确授权的系统、账号、数据和环境；同域其他应用不自动视为已授权。
- 不因创建测试数据或准备脚本成功就判定业务用例 PASS。
- 对写入结果未知的请求先查询并核实；不盲目重试可能已成功的业务写入。
- 前置数据创建先持久化 `creation_pending` 意图。恢复时必须按场景别名/唯一键及意图 ID 精确查询；查询结果不唯一或无法确认时保持待核实，不自动再次创建。
- 同一个 run 的事件日志和执行状态台账采用单写入者策略；不要让多个 Agent/进程并发写同一文件。
- 执行生命周期台账与业务观察日志分离；`OBSERVATION_RECORDED` 不代表 PASS，须以事件日志中的实际结论为准。
- 报告导出前审阅截图、个人信息和业务敏感内容。自动脱敏不能保证发现全部敏感信息。
- 原始用例、项目源码、凭据、真实业务数据和未脱敏证据不得提交到公共仓库。

## 文档导航

- [Agent 执行规范](SKILL.md)：每次任务的核心流程、边界和判定规则。
- [项目熟悉与复用](references/project-onboarding.md)：首次接入与项目知识沉淀。
- [执行适配分析](references/execution-suitability.md)：UI/API 选择、阻塞与移交。
- [数据准备](references/data-preparation.md)：前置数据探索、创建、复用与保留。
- [公共能力契约](references/capability-contract.md)：公共准备能力的输入、输出和验证要求。
- [结果契约](references/results.md)：事件、检查项、证据和计划绑定规则。
- [执行生命周期](references/execution-lifecycle.md)：Agent 执行状态机、崩溃后事件对账、未知结果恢复与 attempt 约束。
- [质量报告](references/quality-report.md)：报告结构、质量判断与收尾。
- [行为验证](references/behavior-validation.md)：隔离合成场景、Codex/Claude Code 独立评测和 10/10 验收标准；`scripts/evaluate_agent_behavior.py` 汇总证据评分并执行准入门槛。
- [智能决策分层架构](references/intelligent-decision-architecture.md)：执行、证据、感知、分析、决策和恢复建议的职责边界。
- [智能决策规则](references/intelligent-decision.md)：真实执行记录适配、感知输入、根因分析、证据置信度与安全决策规则。
- [CHANGELOG](CHANGELOG.md)：正式版本和未发布改进记录。

## 版本与贡献

- README 维护当前产品能力、安装方式和使用入口，不记录逐次提交历史。
- 采用语义化版本：不兼容的架构/契约调整升主版本（如 2.0.0）；兼容的新能力升次版本（如 1.5.0）；向后兼容的缺陷修复升修订版本（如 1.4.1）。
- 每次正式发布时同步更新 `SKILL.md` 的版本元数据，并在 [CHANGELOG.md](CHANGELOG.md) 记录新增、变更、修复和不兼容调整。
- 未发布的开发内容统一记录在 CHANGELOG 的 `Unreleased` 区域；正式发布时再归入对应版本。
- 变更共享执行规则时，以根目录 `SKILL.md` 为唯一规范来源，并同步检查 Claude Code 入口是否仍正确引用它。

提交变更请通过 Pull Request，并附上行为变化、测试结果及兼容性说明。

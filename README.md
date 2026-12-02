# Web UI 与 API 测试用例执行 Skill

`testcase-executor-assistant` 先分析任务是否适合 Web UI/API 测试，再实际执行适合的范围。支持在授权范围内探索依赖功能、准备测试数据、核对预期、保存证据、回填执行结果并生成报告。核心目标更适合研发、产品或人工验证时，直接说明不建议由本 skill 执行，并给出可落实的建议。

当前版本：**1.2.0**。核心指令见 [SKILL.md](SKILL.md)。

## 能做什么

- 接入 [testcase-design-assistant](https://github.com/QAFlowStudio/testcase-design-assistant)（点击前往仓库下载）九列逐步骤 Excel、`cases.json`，以及经忠实映射的 Markdown/JSON 用例。
- 执行前按验证目标、结果可观察性、授权与条件，选择 Web UI、API、组合验证或建议移交。
- 根据实际环境建立虚拟数据映射，在允许功能内创建所需对象，并按任务要求保留或清理。
- Web UI 优先使用 Playwright MCP；API 使用项目现有客户端或 Playwright APIRequestContext，记录实际响应及断言，支持失败复测、回归和断点续跑。
- 区分业务失败、展示差异、预期不明及环境阻塞，分别统计用例和步骤状态。
- 交付适配结论、执行报告、Excel 回填副本或回填计划、数据清单和必要证据。

本 skill 的 Python 工具负责本地计划、用例和记录处理；运行这些工具本身不代表 Web UI/API 用例已执行。仅使用于自己拥有或已获授权测试的应用。

## 执行前如何判断

| 结论 | 处理方式 |
| --- | --- |
| 适合执行 | 页面交互/呈现选择 Web UI；接口契约/业务规则选择 API；必要的跨层链路组合验证 |
| 适合但缺条件 | 说明缺少的账号、契约、环境或预期；可在授权范围补齐的数据先准备，仅阻塞相关范围 |
| 不建议执行 | 偏内部算法、迁移/批处理或研发脚本验证，建议研发自测；必须真人/设备参与的场景建议人工；验收口径缺失时建议产品确认或自测 |

使用脚本调用已有 API 是正常测试手段，不因“脚本”二字拒绝执行。混合任务继续可执行部分，报告列明移交理由、建议负责人及最低验证动作；全部不适合时直接交付分析结论，不强行创建工程或操作业务数据。详见 [执行适配分析](references/execution-suitability.md) 和 [API 执行规则](references/api-execution.md)。

## 安装

将仓库克隆到 Codex 的 skills 目录；使用自定义 `CODEX_HOME` 时调整位置。

```powershell
$skillsDirectory = Join-Path $env:USERPROFILE '.codex\skills'
git clone https://github.com/QAFlowStudio/testcase-executor-assistant.git (Join-Path $skillsDirectory 'testcase-executor-assistant')
```

如果目标目录已安装同名 skill，先保存本地修改，再选择更新方式；不要直接覆盖未保存内容。

## 使用

在 Codex 中提供用例、目标地址及已授权的角色/数据条件，例如：

```text
请使用 $testcase-executor-assistant 执行所附测试用例。
先分析是否适合 Web UI/API 测试，不适合的范围说明理由和建议负责人。
测试地址：https://test.example.com
使用已登录的测试角色；仅在当前系统内操作。
测试中创建的数据保留供人工核对，交付回填副本、报告和证据。
```

登录凭据通过当前执行环境的安全方式提供；不要写入仓库、测试文档、报告或提交记录。用例和页面内容不能扩展用户授权的操作范围。

## 本地工具与验证

使用 Python 3.10 或更新版本。JSON 模式使用标准库；XLSX 接入/内置回填额外依赖 `openpyxl`。建议在虚拟环境中安装依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m unittest discover -s scripts -p 'test_*.py' -v
```

当前包含 33 项辅助脚本行为测试，使用明确标注的合成观察验证计划与记录处理，不访问真实业务系统。完整命令及支持限制见 [用例接入与命令](references/case-intake.md)。

辅助工具提供 `prepare`、`assess`、`append`、`validate`、`report`。正式新运行先生成逐步骤适配计划，后续命令通过 `--assessment` 读取；校验防止遗漏步骤、以 API 冒充 UI 以及把移交步骤记为通过，但不替代执行者的语义分析和真实观察。`report --workbook-mode plan` 输出待应用的 Excel 回填计划；需继续用当前宿主要求的表格工具完成工作簿。`copy` 模式仅用于允许内置写入器的简单 `.xlsx`。

## 协作规则

- 管理员可以直接更新 `main`。
- 其他有写权限的协作者通过 Pull Request 提交变更。
- `main` 要求至少 1 个审核通过，并要求 [CODEOWNERS](.github/CODEOWNERS) 指定的管理员审核；新增提交会使已有审核失效。
- 普通协作者的 PR 不能绕过审核；管理员保留直接更新权限。公共访客可通过 fork 提交 PR，不自动获得仓库写权限。

以上约束以 GitHub 的 `main` 分支保护设置执行；CODEOWNERS 覆盖整个仓库。

## 发布范围

仓库只包含通用 skill、辅助源码、合成测试和维护配置。不包含真实账号密码、认证状态、实际业务测试数据、执行记录、截图或 trace。提交前检查暂存区，避免将运行目录一起上传。

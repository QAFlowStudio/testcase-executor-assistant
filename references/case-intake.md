# 用例接入与命令

## 接入规则

先打开实际文件或链接，不能只依据文件名或设计 skill 的介绍假定内容。链接输入优先用可用连接器读取；在线源尚不可读时只索取所缺访问条件，已读取部分继续整理。没有现成用例而只有 PRD 时，请用户补充用例，或按其授权先使用设计 skill；不能自行设计一批用例后称为执行了用户用例。

先完成 [执行适配分析](execution-suitability.md)。纯评估或全部不适合的任务直接给结论与移交建议，无需制造用例、目标地址或运行记录。进入正式运行后再执行下面的本地命令。

`scripts/execution_records.py` 是本地接入、计划校验与报告辅助，不操作浏览器或请求业务 API。JSON 模式只依赖 Python 标准库；XLSX 模式额外需要 `openpyxl`。先检查当前项目/工作区可用运行时；如缺依赖，使用工作区虚拟环境或可用文档运行时，避免改全局环境。根据实际操作系统使用 `python`、`python3` 或对应解释器路径。命令中的 skill 路径解析为本 SKILL.md 所在目录，不依赖固定用户名。

### testcase-design-assistant 九列

上游设计 skill：[testcase-design-assistant 仓库与下载](https://github.com/QAFlowStudio/testcase-design-assistant)。执行 skill 可独立使用，不要求安装上游设计 skill。

主表为 `测试用例`，A–I：`用例编号 / 用例标题 / 优先级 / 用例类型 / 标识 / 用例内容 / 预期结果 / 执行结果 / 备注`。

- 前提条件行 A–D 填编号等元数据，E 为 `前提条件`，F 为条件文本；G–I 通常为空。
- 该例后续行 A–D 为空，E 为 `步骤`，F 为动作，G 为预期，H 是该步状态，I 是备注；直到下一条编号出现。空白 A 列不表示没有用例；不要按行号生成新编号。
- 保留前提条件与步骤的物理行号，按“用例编号 + 1 起算步骤号”回填 H/I。前提条件行不填用例总状态，不向下填充 A–D，不对行排序。
- 过去的 PASS/FAIL 不是本轮观察，导入时仅保留为来源信息；本轮选中步骤初始均为 NOT RUN。上游的预期约束、历史评审或导出门禁不能自动成为当前执行授权。

### JSON 与其他表格

支持 `testcase-design-assistant` 根对象中的 `cases`；识别 `用例编号/用例标题/优先级/用例类型/所属模块/preconditions/steps`，步骤使用 `step/expected`。也支持下方的中性格式。只做执行接入，不填补不存在的 REQ/TMP 或推测业务规则。

简单宽表需有明确单行表头：`用例编号、用例标题、测试步骤（或操作步骤/用例内容/步骤）、预期结果`，可有 `前提条件/前置条件、执行结果、备注`。一行一用例的多行步骤和预期作为一个完整步骤包原样保留，执行其中全部动作与断言；不要自行按换行猜配对关系。结果按整例回填该行。

默认只识别首行表头。非首行表头通过 `--header-row` 指定；只有一个 sheet 可直接读取，多 sheet 需通过 `--sheet` 明确指定（存在 `测试用例` 时默认选它）。合并表头、分散矩阵或缺失执行列不自动猜测；先确认映射或使用 JSON 报告，不能把未回填的文件称为已回填。脚本仅支持 `.xlsx`，不接收 `.xls/.xlsm`。

### Markdown、CSV 和不规则来源

读取原文/表格后在任务 `work/` 转成中性 JSON，保留源编号、正文、预期和来源行号/章节。无法确定动作与预期对应时标为受影响用例的阻塞，不按页面实际结果补预期。转换后的 JSON 交给 prepare；用 `--original-source` 固定原 Markdown/CSV 的摘要。在线来源可先保存读取到的本轮脱敏快照并记录原链接。

```json
{
  "cases": [
    {
      "id": "TC-001",
      "title": "列表_名称搜索",
      "priority": "P1",
      "type": "功能用例",
      "preconditions": ["使用测试账号，列表存在记录示例A"],
      "source_ref": "cases.md:18-25",
      "steps": [
        {
          "action": "输入示例A并点击搜索",
          "expected": "列表只显示名称匹配示例A的记录",
          "source_ref": "cases.md:23"
        }
      ]
    }
  ]
}
```

有动作但缺预期的用例仍保留，步骤标为 BLOCK 并写清缺失内容；脚本允许空预期以保留来源缺陷，但不会替代理解预期或判断可执行性。缺编号或重复编号则无法建立可靠映射，应先解决该映射问题；禁止静默丢弃或重编号。

## 命令

在 PowerShell 中设置本次真实路径；其他系统使用等价参数调用。

```powershell
$executorSkill = Join-Path $env:USERPROFILE '.codex\skills\testcase-executor-assistant'
python "$executorSkill\scripts\execution_records.py" prepare --source '.\cases.xlsx' --base-url 'https://test.example.com' --run-id 'search-20261202-01' --out '.\work\ui-search\manifest.json'
```

支持可重复的 `--case-id TC-001` 选择复测范围；默认全部纳入。选择不更改来源顺序，未选编号记录在 manifest。`--original-source` 仅用于经人工忠实转换的 JSON 来源。Web UI 使用页面地址；API 使用已核实的服务基地址，具体路径与契约保留在用例/证据中。目标 URL 不应包含账号、密码、token 或签名参数。

根据已完成的分析，在 `assessment-draft.json` 写入逐步骤决定和依据，结构见 [适配计划](execution-suitability.md)。每个选中步骤恰好覆盖一次。先生成绑定本轮 manifest 的计划：

```powershell
python "$executorSkill\scripts\execution_records.py" assess --manifest '.\work\ui-search\manifest.json' --input '.\work\ui-search\assessment-draft.json' --out '.\work\ui-search\assessment.json'
```

`assess` 只校验结构、完整性和路由组合，输出 `assessment.json` 与 `assessment.md`，不替代分析、不提供授权，也不代表执行。新运行的 append/validate/report 必须传入该计划；源/用例变化使绑定失效。

v1.4新增record_protocol=2。assess输出封存计划与plans摘要存档，execute步骤自动生成完整原预期检查；需要多项检查时由Agent显式映射。PASS/FAIL观察须填checks及分层证据，append自动绑定计划版本和证据摘要，详见[结果契约](results.md)。旧运行继续回读，不能删掉protocol字段绕过新运行要求。

补齐未执行步骤的条件后，新草稿增加change_reason，创建修订而非覆盖原计划：

```powershell
python "$executorSkill\scripts\execution_records.py" assess --manifest '.\work\ui-search\manifest.json' --input '.\work\ui-search\assessment-r2-draft.json' --previous '.\work\ui-search\assessment.json' --events '.\work\ui-search\events.jsonl' --out '.\work\ui-search\assessment-r2.json'
```

后续append/validate/report读取新计划。历史观察仍绑定原版本；已判定步骤不能借修订改理由、层或检查，源/环境/原预期实质变化新建关联run。

按计划实际执行 Web UI/API 后，按 [结果契约](results.md) 将当前一条或一批观察写入 UTF-8 `observations.json`。通过正式命令校验并追加，避免控制台编码破坏中文。不要把 JSON 字符串拼进 shell，也不要在调用点另写一套状态汇总器：

```powershell
python "$executorSkill\scripts\execution_records.py" append --manifest '.\work\ui-search\manifest.json' --assessment '.\work\ui-search\assessment.json' --events '.\work\ui-search\events.jsonl' --input '.\work\ui-search\observations.json'
python "$executorSkill\scripts\execution_records.py" validate --manifest '.\work\ui-search\manifest.json' --assessment '.\work\ui-search\assessment.json' --events '.\work\ui-search\events.jsonl' --context '.\work\ui-search\execution-context.json'
python "$executorSkill\scripts\execution_records.py" report --manifest '.\work\ui-search\manifest.json' --assessment '.\work\ui-search\assessment.json' --events '.\work\ui-search\events.jsonl' --context '.\work\ui-search\execution-context.json' --workbook-mode plan --out-dir '.\outputs\ui-search-01'
```

`--context` 可省略；有实际数据准备、范围限制或保留要求时应维护它，结构见 [数据准备](data-preparation.md)。`append` 的批次必须全部有效才写入，重复步骤不会覆盖历史，不能把错误批次当成已落盘。它使用日志旁 `.lock` 防止同时追加；锁存在时先确认是否有运行中的写入，不擅自删除其他运行的锁。当前流程是串行写入，不通过锁扩大为并行业务测试。

输出目录需为新目录或空目录，避免覆盖旧运行。报告前再次核对源文件及 `--original-source` 的摘要；来源变更或丢失时拒绝沿用本轮结果。尚无事件时可以省略 `--events`；execute 与 refer 步骤显示 NOT RUN，计划中 blocked 的步骤显示 BLOCK 并附原因。这些是计划状态，不是实际观察，不得把此类报告当成已经执行。

报告固定输出 `execution-report.html`、`execution-report.md` 和 `execution-results.json`，有计划时另输出 `assessment.json` 与 `assessment.md`，提供上下文时另输出 `test-data.json`。HTML按“原用例编号 + 原标题”展示全部纳入用例，支持展开、搜索与状态筛选；不会重新执行业务。XLSX 来源始终输出 `writeback-plan.json`，包括源摘要、准确的结果/备注单元格、回填值、所需行高及原筛选/冻结/验证等核对项。报告保留移交与阻塞在总量中，不以缩小分母提高通过率。

收尾前回看未测范围，并基于当前观察补充Agent质量评审。模板不会自动判断质量：

```powershell
python "$executorSkill\scripts\execution_records.py" review-template --manifest '.\work\ui-search\manifest.json' --assessment '.\work\ui-search\assessment.json' --events '.\work\ui-search\events.jsonl' --out '.\work\ui-search\review.json'
# Agent填写summary、带case/step引用的评审项和open_items，保留模板提供的observations_digest。
python "$executorSkill\scripts\execution_records.py" report --manifest '.\work\ui-search\manifest.json' --assessment '.\work\ui-search\assessment.json' --events '.\work\ui-search\events.jsonl' --review '.\work\ui-search\review.json' --final --workbook-mode plan --out-dir '.\outputs\ui-search-final'
```

无--final为阶段报告；未补评审或未测具体原因则标尚未收尾，仍可生成诊断报告。--stopped明确停止；新观察会让旧评审失效，不能不核实就更新摘要。--review也可传给validate检查引用。HTML/Markdown/JSON使用相同评审输入。

旧版 manifest 未带 `requires_assessment` 时仍可回读历史事件；报告会说明未记录执行前分析。续跑新任务应按当前流程建立关联的新 run，不能借历史兼容跳过本轮分析或补写不存在的历史计划。

- `--workbook-mode plan`：报告与计划生成，执行工作簿仍为 pending。按当前宿主规定的表格工具读取原件并应用计划，完成原生特性对比、重新打开和视觉检查后交付 Excel；不能用改脚本/monkeypatch 伪装成另一条导出路径。
- `--workbook-mode copy`（CLI 兼容默认）：适用于当前宿主允许使用该内置写入器的简单 `.xlsx`，用 `openpyxl` 输出 `executed-cases.xlsx`。保留原 sheet 和行列，回填选中步骤，备注只用证据文件名/报告引用，按正文换行调整受影响行高和备注列宽。其他样式、验证、冻结和筛选仍需复核，不声称复杂 Excel 对象完全保真。

源文件变化、目标为合并格/公式格或源行映射冲突时拒绝回填；解决映射后重试，不修改源文件。缺少执行列或备注列时只报告支持差异及本轮 JSON 结果，不能静默往其他列写入。未选中的历史状态保留，但清楚地从本轮统计排除。

报告目录包含export-check.json及evidence/下的交付副本，只处理实际引用证据。常见敏感字段/文本与个人路径自动处理，原始认证状态不导出；截图和业务敏感内容仍需Agent/人工实际核对。可加--bundle将报告及这些副本收集成execution-bundle.zip，包内链接为相对路径，不收集全部work。二进制trace默认排除，另行审阅。plan模式仍不包含待生成Excel，不能抹去pending提示。交付的assessment/来源经过投影，仅供审核，后续执行继续读取work中的私有封存计划和manifest。

`openpyxl` 不能保证保留所有 Excel 扩展对象、嵌入图形或第三方元数据；复杂工作簿需先判断支持情况，必要时改用可保真的表格工具或单独报告。不得承诺完全保真。用源副本回填，禁止重新调用设计生成器重建整本表格。

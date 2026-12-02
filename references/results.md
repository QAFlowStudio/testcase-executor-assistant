# 结果、复测与报告契约

## 逐步事件

`manifest.json` 固定本轮源及用例，`events.jsonl` 是只追加的实际观察记录。每行是一个 JSON 对象，UTF-8，不能把密码、cookie、完整 token 或认证文件写进去。

```json
{"run_id":"search-20261202-01","case_id":"TC-001","attempt":1,"step":1,"status":"PASS","actual":"列表显示1条，名称为示例A","observed_at":"2026-12-02T15:30:00+08:00","ui_observed":true,"evidence":["../../outputs/ui-search-evidence/TC-001-a1-s1.txt"]}
```

- `case_id` 与 `step` 必须是 manifest 中的真实编号/1 起算步骤；`attempt` 为正整数。
- `observed_at` 使用带时区的真实观察时间。示例时间仅作格式演示。
- `status` 只能是 `PASS / FAIL / BLOCK / NOT RUN`。`actual` 为非空的事实/原因，不能只重复预期。
- PASS/FAIL 要求 `ui_observed: true` 且 `evidence` 至少有一个已存在、非空的本地文件。文件相对路径以 events 文件所在目录为基准，也可用绝对路径。报告会重新核实文件存在，但不能机械证明其内容确实支持判断，主代理仍须核对。
- BLOCK/NOT RUN 额外要求非空 `reason`；`ui_observed` 按事实记录，不能观察时为 false，evidence 可为空。
- 可选 `category`：`product / environment / data / authentication / tooling / requirement / dependency / scope / authorization`。FAIL 通常为 product；依据不足时 BLOCK 并解释分类。
- 可选 `defect_id`、`cleanup`（字符串，记录本例数据恢复情况）。同一失败根因复用 defect_id；不等于已向外部工单系统创建缺陷。
- 可选 `comparison_basis`：本步用哪个来源/业务含义判定，例如“来源将 Top1 用作第一名语义，已核对首行对象和刷新后顺序”；不要仅填写“看起来一样”。精确文字/金额/单位/权限等约束仍须按来源断言。
- 可选 `observation`：`{"id":"OBS-001","kind":"presentation","description":"数字1与用例中的Top1表示相同排名，存在展示命名差异"}`。kind 为 presentation / expectation / tooling / data；用于记录不直接等于已确认产品缺陷的差异，不能通过此字段隐藏真实 FAIL。是否满足本步仍由原预期与判定依据决定。
- 可选 `shared_observation_id`：多个步骤共享同一次真实 UI 操作的编号。各例前提及预期必须同时满足，报告显示共享关系；只引用同一张图不能证明这些用例独立执行。

同一 run + case + attempt + step 不允许重复。落盘前验证对象与证据；恢复到相同未执行步骤时继续追加，重新执行已判定步骤时新建 attempt，不能修改旧事件或追加相同键来覆盖历史。发现录入错误时保留原文件并建立修正后的新运行，说明关联与更正原因。

写入使用 `append --input <UTF-8 JSON文件>`，接受一个完整事件或事件数组。脚本检查来源、证据、时间、重复键和整批数据后追加，不自动猜测时间、补 PASS 或创建观察证据。先在本轮实际状态下记录，再生成报告。

缺失事件自动显示 NOT RUN，不自动显示 PASS。输入原有的执行结果不算本轮事件。

## 汇总与复测

每例当前状态只使用该例最大 attempt 的事件，缺少的步骤仍为 NOT RUN，绝不从前一次 attempt 取 PASS 填缺口。

1. 任一步 FAIL → 用例 FAIL。
2. 无 FAIL 且任一步 BLOCK → 用例 BLOCK。
3. 全部步骤 PASS → 用例 PASS。
4. 其他情况 → 用例 NOT RUN。

FAIL 后依赖步骤不再执行，保留 NOT RUN；独立断言可继续观察。预期非法输入被拒绝时，符合原预期应为 PASS，不能按“页面报错”判 FAIL。源材料缺预期时不能写 PASS，受影响步骤记 BLOCK。

报告保留全部 attempt，标出“先失败后通过”的复测例、历史失败、当前未完整复测、工具修正与环境变更。用户明确只做部分断言时报告实际范围，不把该例聚合为全例通过。

通过率分母仅为有明确判定的 PASS+FAIL，并同时展示本轮总量和 BLOCK/NOT RUN。不要将用例通过率称为需求覆盖率或发布准入结论。步骤统计与用例统计不可混加；跨角色/浏览器的同编号运行应独立建 run，避免结果相互覆盖。

在原预期及来源仅要求业务含义、且存在明确等价依据时，展示别名差异可记 PASS + observation。来源明确要求精确字样时仍可 FAIL；无法确定“精确文字”还是“业务含义”且影响判定时记 BLOCK。不得为了降低失败率事后放宽预期，也不将同一口径歧义复制成多条已确认产品 bug。历史报告保持原结论，规范优化不自动改写已交付运行。

报告分开给出当前失败组数（按 defect_id，未指定时按用例/步骤）、差异观察组数（按 observation.id）和受影响用例/步骤数。分组仅表示已记录的归并依据，机器不推断根因相同。历史 attempt 仍在缺陷和事件明细中；当前统计只使用每例最新 attempt。

## 缺陷与交付

`report` 生成的报告包含统计、逐例状态、逐步实际与证据、全部事件和按 defect_id 聚合的失败。主代理在同一报告补充需要业务判断的严重程度、重现条件、清理遗留和执行限制，不为凑字段虚构版本、负责人、根因或工单链接。

每项失败最少包含：

- 用例编号、attempt、步骤号、目标环境和角色别名。
- 可重复的操作及必要数据（脱敏）、原预期、实际差异。
- 本次证据、首次观察时间、是否复测及当前结论。
- 确认的影响；根因未确认时明确是现象，不给未经验证的归因。

通过 `--context` 传入与当前 run_id 匹配的上下文，report 自动呈现浏览器、允许/排除范围、数据策略与数据清单。支持顶层字段仅为 run_id / role / build / browser / allowed_origins / excluded_systems / data_policy / data / limitations；其他私有状态另放 work，不传入报告。数据条目要有 alias，case_ids 指向真实用例。执行者补充未核实内容，脚本不会猜测角色、版本或授权。仅完成本地记录，不意味着已修复产品、提交缺陷或在线回填。

交付前运行 validate，并核对源摘要、所有选中步骤、统计分母、证据内容/脱敏和最新 attempt。Excel 重新打开后逐一核对 A–G 等未授权列、sheet、顺序、筛选、冻结、验证和常见样式；仅按新增备注需要改动备注列宽及受影响行高，渲染典型 PASS/FAIL/BLOCK 行确认不裁切。工具丢失筛选等原生特性时修复并验证，不能只看导出成功。

最终回复给出两层状态、主要发现与阻塞、执行副本/报告/必要证据链接及保留数据。案例层没有 NOT RUN 不等于所有步骤执行：BLOCK 用例内仍可能有依赖步骤 NOT RUN，需明确说明。数据只按允许范围准备，不能以“完成测试”为由进入被排除的系统。

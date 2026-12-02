# 结果、复测与报告契约

## 逐步事件

`manifest.json` 固定本轮源及用例；新运行先用 `assess` 生成逐步骤 `assessment.json`。`events.jsonl` 是只追加的实际观察记录，不用分析结论伪造观察。每行是一个 JSON 对象，UTF-8，不能把密码、cookie、完整 token 或认证文件写进去。

```json
{"run_id":"search-20261202-01","case_id":"TC-001","attempt":1,"step":1,"method":"web_ui","status":"PASS","actual":"列表显示1条，名称为示例A","observed_at":"2026-12-02T15:30:00+08:00","ui_observed":true,"evidence":["evidence/TC-001-a1-s1.txt"],"checks":[{"id":"expected","status":"PASS","actual":"核对本步全部原预期成立","observations":[{"layer":"web_ui","actual":"本次列表显示匹配记录","evidence":["evidence/TC-001-a1-s1.txt"]}]}]}
```

- `case_id` 与 `step` 必须是 manifest 中的真实编号/1 起算步骤；`attempt` 为正整数。
- `observed_at` 使用带时区的真实观察时间。示例时间仅作格式演示。
- `status` 只能是 `PASS / FAIL / BLOCK / NOT RUN`。`actual` 为非空的事实/原因，不能只重复预期。
- `method` 为 `web_ui / api / hybrid / none`。PASS/FAIL 必须符合计划中的 execute 路由；`none` 表示未实测，不能判 PASS/FAIL。旧版事件缺 method 时按 web_ui 回读，新事件明确填写。
- PASS/FAIL的evidence至少有一个已存在、非空文件。web_ui要求ui_observed=true，api要求api_observed=true；hybrid PASS要求两者均true并有必要分层检查，hybrid早期FAIL可保留尚未观察层的明确缺口，见下方新版契约。API使用脱敏请求/响应及断言记录，无需截图或伪造UI观察。
- 文件相对路径以events文件所在目录为基准。append保存每个证据的SHA-256、大小、媒体类型和原位置；validate/report检测内容改变，出现不一致先调查被覆盖证据，不重写旧事件。报告复制为脱敏相对链接并分别保留原始/副本摘要。文件完整性不能证明语义正确，执行者仍须核对。
- BLOCK/NOT RUN 额外要求非空 `reason`；观察标志按事实记录，不能观察时为 false，evidence 可为空。计划 refer 仅能记 NOT RUN，method 使用 none；计划 blocked 仅能记 BLOCK/NOT RUN。条件补齐后的执行须保留计划修订记录，不能让旧 blocked 计划直接接受 PASS。
- 可选 `category`：`product / environment / data / authentication / tooling / requirement / dependency / scope / authorization`。FAIL 通常为 product；依据不足时 BLOCK 并解释分类。
- 可选 `defect_id`、`cleanup`（字符串，记录本例数据恢复情况）。同一失败根因复用 defect_id；不等于已向外部工单系统创建缺陷。
- 可选 `comparison_basis`：本步用哪个来源/业务含义判定，例如“来源将 Top1 用作第一名语义，已核对首行对象和刷新后顺序”；不要仅填写“看起来一样”。精确文字/金额/单位/权限等约束仍须按来源断言。
- 可选 `observation`：`{"id":"OBS-001","kind":"presentation","description":"数字1与用例中的Top1表示相同排名，存在展示命名差异"}`。kind 为 presentation / expectation / tooling / data；用于记录不直接等于已确认产品缺陷的差异，不能通过此字段隐藏真实 FAIL。是否满足本步仍由原预期与判定依据决定。
- 可选 `shared_observation_id`：多个步骤共享同一次真实 UI/API 操作的编号。各例前提及预期必须同时满足，报告显示共享关系；只引用同一证据不能证明这些用例独立执行。

同一 run + case + attempt + step 不允许重复。落盘前验证对象与证据；恢复到相同未执行步骤时继续追加，重新执行已判定步骤时新建 attempt，不能修改旧事件或追加相同键来覆盖历史。发现录入错误时保留原文件并建立修正后的新运行，说明关联与更正原因。

写入使用 `append --input <UTF-8 JSON文件>`，接受一个完整事件或事件数组。脚本检查来源、证据、时间、重复键和整批数据后追加，不自动猜测时间、补 PASS 或创建观察证据。先在本轮实际状态下记录，再生成报告。

无事件时，execute 步骤显示 NOT RUN；refer 步骤显示 NOT RUN 并附移交理由、建议人及下一步；计划 blocked 步骤显示 BLOCK。这是基于计划生成的未执行状态，history 仍为空，method 为 none，不属于实际执行事件。输入原有的执行结果不算本轮事件。

API 观察示例（仅为结构示例，不是执行证据）：

```json
{"run_id":"sample-run","case_id":"API-001","attempt":1,"step":1,"method":"api","status":"PASS","actual":"HTTP 400且参数错误契约满足预期","observed_at":"2026-12-02T15:30:00+08:00","api_observed":true,"evidence":["evidence/API-001-a1-s1.json"],"checks":[{"id":"expected","status":"PASS","actual":"状态、业务码及字段断言通过","observations":[{"layer":"api","actual":"HTTP 400，业务码INVALID_PAGE，page字段错误","evidence":["evidence/API-001-a1-s1.json"]}]}]}
```

## v1.4观察契约与兼容

新manifest带`record_protocol: 2`，新计划schema为2。每个execute步骤默认有`id=expected`的完整原预期检查；复合预期可由Agent在计划中显式映射多个checks，每项引用原预期中的原文片段和所需layers，不能按换行猜拆或增加预期。每个必要检查都有结果，PASS要求全部必要检查PASS；FAIL至少有一项失败，未执行的必要检查保持NOT RUN/BLOCK。hybrid所需UI/API各有实际观察与事件内证据引用，可引用同一份有效综合证据。

组合步骤某层先观察到明确失败时可以FAIL，不强行执行依赖后续层，也不伪造另一层观察。失败检查至少有真实分层证据；工具显式列出unobserved_required_layers，报告说明该结论不代表组合验证完整执行。组合PASS仍要求全部必要层检查通过。

append自动绑定`plan_digest`与`evidence_metadata`，调用者提供真实checks，不能通过工具补造观察。分层观察结构为`layer / actual / evidence`；不能引用该事件外的任意文件。BLOCK/NOT RUN不要求假观察，但需要具体原因。旧版无checks、计划版本或证据摘要的记录可回读，报告标明历史限制，不补造旧字段。

计划在`plans/<digest>.json`存档，事件绑定当时的版本。修改草稿后用`assess --previous <旧计划> --events <日志> --out <新计划>`建立修订；补齐未执行步骤可继续，同一run已判定步骤的理由、层与检查不能事后改写。旧版未版本化运行需关联新run进入新版契约。

## 汇总与复测

每例当前状态只使用该例最大 attempt 的事件，缺少的步骤仍为 NOT RUN，绝不从前一次 attempt 取 PASS 填缺口。

1. 任一步 FAIL → 用例 FAIL。
2. 无 FAIL 且任一步 BLOCK → 用例 BLOCK。
3. 全部步骤 PASS → 用例 PASS。
4. 其他情况 → 用例 NOT RUN。

FAIL 后依赖步骤不再执行，保留 NOT RUN；独立断言可继续观察。预期非法输入被拒绝时，符合原预期应为 PASS，不能按“页面报错”判 FAIL。源材料缺预期时不能写 PASS，受影响步骤记 BLOCK。

报告保留全部 attempt，标出“先失败后通过”的复测例、历史失败、当前未完整复测、工具修正与环境变更。用户明确只做部分断言时报告实际范围，不把该例聚合为全例通过。

通过率分母仅为有明确判定的 PASS+FAIL，并同时展示本轮总量和 BLOCK/NOT RUN。判定完成比例为 (PASS+FAIL)/全部纳入用例，移交步骤及其用例仍保留在分母中；无明确判定时通过率为 N/A。没有 FAIL 不等于测试通过。不要将用例通过率称为需求覆盖率或发布准入结论。步骤统计与用例统计不可混加；跨角色/浏览器的同编号运行应独立建 run，避免结果相互覆盖。

首页将上述判定比例明确命名为“用例已有结论比例”，同时展示“步骤已判定比例”。例如唯一用例首步FAIL、次步未测，用例已有结论为100%，步骤已判定为50%；不能表述成整例充分执行。

在原预期及来源仅要求业务含义、且存在明确等价依据时，展示别名差异可记 PASS + observation。来源明确要求精确字样时仍可 FAIL；无法确定“精确文字”还是“业务含义”且影响判定时记 BLOCK。不得为了降低失败率事后放宽预期，也不将同一口径歧义复制成多条已确认产品 bug。历史报告保持原结论，规范优化不自动改写已交付运行。

报告分开给出当前失败组数（按 defect_id，未指定时按用例/步骤）、差异观察组数（按 observation.id）和受影响用例/步骤数。分组仅表示已记录的归并依据，机器不推断根因相同。历史 attempt 仍在缺陷和事件明细中；当前统计只使用每例最新 attempt。

## 缺陷与交付

以HTML为主向测试人员交付，具体审阅维度见 [质量报告](quality-report.md)。名称显示原“用例编号 + 用例标题”，所有纳入用例均保留；Agent交互观察与脚本观察使用同一结果来源。已有pytest项目可沿用pytest-html，不把报告渲染当业务重跑。

`report` 生成的报告包含适配决定、执行与移交范围、建议负责人/下一步、统计、逐步实际层与证据、全部事件和按 defect_id 聚合的失败。区分适配决定与执行判定；不把 refer 包装成 FAIL 或 PASS。主代理在同一报告补充需要业务判断的严重程度、重现条件、清理遗留和执行限制，不为凑字段虚构版本、负责人、根因或工单链接。

每项失败最少包含：

- 用例编号、attempt、步骤号、目标环境和角色别名。
- 可重复的操作及必要数据（脱敏）、原预期、实际差异。
- 本次证据、首次观察时间、是否复测及当前结论。
- 确认的影响；根因未确认时明确是现象，不给未经验证的归因。

通过 `--context` 传入与当前 run_id 匹配的上下文，report 自动呈现浏览器、允许/排除范围、数据策略与数据清单。支持顶层字段仅为 run_id / role / build / browser / allowed_origins / excluded_systems / data_policy / data / limitations；其他私有状态另放 work，不传入报告。数据条目要有 alias，case_ids 指向真实用例。执行者补充未核实内容，脚本不会猜测角色、版本或授权。仅完成本地记录，不意味着已修复产品、提交缺陷或在线回填。

交付前运行 validate，并核对源摘要、所有选中步骤、统计分母、证据内容/脱敏和最新 attempt。Excel 重新打开后逐一核对 A–G 等未授权列、sheet、顺序、筛选、冻结、验证和常见样式；仅按新增备注需要改动备注列宽及受影响行高，渲染典型 PASS/FAIL/BLOCK 行确认不裁切。工具丢失筛选等原生特性时修复并验证，不能只看导出成功。

最终回复给出两层状态、主要发现与阻塞、执行副本/报告/必要证据链接及保留数据。案例层没有 NOT RUN 不等于所有步骤执行：BLOCK 用例内仍可能有依赖步骤 NOT RUN，需明确说明。数据只按允许范围准备，不能以“完成测试”为由进入被排除的系统。

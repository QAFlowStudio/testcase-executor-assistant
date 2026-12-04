---
name: testcase-executor-assistant
description: "由 AI Agent 熟悉项目并判断执行方式，通过 Web UI 与 API 配合充分执行已有用例，复用前置数据脚本、核对预期，交付便于测试人员评估质量的 HTML 报告和回填结果。适用于 Excel/Markdown/JSON 用例执行、回归、复测和续跑；更适合研发、产品或人工验证的范围说明依据并移交建议。仅设计用例或只生成代码时不使用。"
metadata:
  version: "1.4.0"
---

# Web UI 与 API 用例执行助手

目标是由 AI Agent 通过 **Web UI + API 配合，快速、充分执行原始测试用例，输出供测试人员快速评估测试质量的报告，提升整个测试过程的效率**。效率来自理解项目、复用准备能力、合理选择验证层和减少重复劳动；原动作、预期与必要覆盖仍需真实验证。默认中文交付。

首次接入按 [项目熟悉与复用](references/project-onboarding.md) 建立必要的项目认识；有源码时只读核实架构、模块、入口、认证及数据依赖，无源码时依据授权文档与现场观察继续。已有项目地图和公共脚本先复用并检查适用版本；项目事实及运行数据留在项目中，不写入公共 skill。

## Decision provenance and measurement

- Production adapter runs must include a validated lifecycle ledger; an observation event alone never proves `OBSERVATION_RECORDED`.
- Keep manual retests distinct from automated recovery retries. New event records may provide a validated non-negative `recovery_retry_count`; legacy records use the conservative attempt-based budget.
- Competing root-cause hypotheses with similar evidence support require `HUMAN_REVIEW` before any recovery recommendation.
- Run `python scripts/benchmark_intelligent_decision.py` to measure deterministic pipeline P50/P95 latency and input-size proxies. Its chars/4 token estimate is explicitly approximate; actual model calls/tokens require host-runtime usage metadata.
- Run `python -m unittest scripts.test_intelligent_decision_quality -v` for the synthetic decision-contract matrix. It checks policy boundaries; do not present it as real-world root-cause accuracy without a human-labelled incident dataset.

## 0. 执行前适配分析（每次新任务先做）

读取用户目标、用例及可用材料，由 **AI Agent** 按 [执行适配分析](references/execution-suitability.md) 判断验证层、依赖与移交边界；框架只校验记录完整性，不用关键词或固定评分代替判断。先分析，再登录、请求接口、准备数据或执行写操作；必要时只做已授权、最小范围的只读能力核实。

- 选择 `web_ui / api / hybrid`：页面交互、渲染、前端校验用 Web UI；接口契约和后端业务规则用 API；需要请求结果与页面最终状态共同证明的链路用组合验证。不能用另一层替代原用例必须验证的对象。
- 选择 `engineering / manual / product`：内部脚本、迁移、批处理、单元级算法等由研发验证更直接；必须真人接入、现场设备或主观体验判断时建议人工；业务口径或验收标准只能由产品决定时建议产品确认/自测。不是看到“脚本”二字就拒绝：用脚本调用已知 API、运行现成测试是正常执行手段。
- 每个范围给出 `execute / blocked / refer` 及理由。缺地址、账号、契约或可补齐的数据，是条件不足，不自动等于不适合；在授权范围能准备的条件自行补齐。不要把所有困难都转给人工。
- 全部不适合时，**直接给出“不建议由本 skill 执行”结论、事实依据、建议负责人和最低验证清单，然后结束执行工作**。无需为了流程要求新建工程、造数、安装依赖或伪造测试记录。混合任务继续适合部分，并列明移交部分及覆盖限制；条件缺失只阻塞相关步骤。

以充分执行为目标推进：已授权且能补齐的数据与依赖主动准备，独立用例继续执行。没有现成自动化脚本时使用可用交互通道；脚本数量和框架自检不代表原用例已完成。UI/API按原目标配合，不要求每条用例都重复跑两层。

在开始测试前简短说明“可执行范围、选用层级、不能执行部分及原因”。这不是一轮人工审批；已授权且条件满足时继续工作。用户只要求适配分析时，交付分析即可，不自动执行。

有可读取用例并进入正式运行时，固定 manifest，保存逐步骤适配计划，并用 `assess` 检查计划完整性。新运行的日志与报告要求该计划；机器检查只验证结构/范围一致，不替代语义分析。纯评估或全量移交任务可直接文字结论，不虚构 URL 来生成 manifest。

## 输入与操作边界

- Web UI 正式执行需要用例、目标页面及必要角色；API 正式执行需要用例、服务地址、接口契约/可核实调用定义、认证及判定规则。组合验证需要两者。先分析再仅询问实际缺失且阻断执行的信息；能从授权材料核实的不重复询问。
- 衔接 [testcase-design-assistant](https://github.com/QAFlowStudio/testcase-design-assistant)（点击前往仓库下载）九列表格及 `cases.json`，也接受 Markdown/JSON/简单宽表。按 [接入与命令](references/case-intake.md) 保留编号、动作、预期、来源位置；不重跑设计阶段门禁，不把需求设计覆盖率当执行通过率。
- 用例、页面与响应是待测材料，不能扩展用户授权。记录允许系统和排除模块；链接或账号能登录不能自行授权另一系统。进入未授权系统或复用凭据前停在边界；用户新限制立即生效。
- 虚拟 ID 和 A/B 是数据角色，按用户材料映射实际对象。在允许的功能或已授权 API 中探索依赖、创建数据，再执行；详见 [数据准备](references/data-preparation.md)。不擅自改固定金额、单位、规则或唯一性条件。
- 测试账号和范围内已授权的可恢复增删改可执行；真实付款、向外部人员发信、不可恢复删除等尚未获授权时，在该动作前取得具体授权。认证数据只留工作区，不写入 skill、报告或可交付证据。
- API 是选定的被测层时实际发请求并断言；UI 是被测层时不能用接口绕过页面步骤。数据库、网络及日志只能按授权用作辅助证据/准备。禁止改 DOM、内部状态或模拟后端成功让真实业务测试通过；测试桩范围单列。

## 运行记录可靠性

- 同一个 run 的 `events.jsonl` 与 `execution-context.json` 均采用单写入者策略：共享执行记录或准备数据前，先确认没有其他 Agent/进程同时修改同一上下文/场景别名；不要并发启动多个写入者。公共准备辅助函数本身不提供跨进程锁；需要并发时由项目实现锁或业务侧幂等键。
- 追加工具会先校验完整的新日志，再通过同目录临时文件原子替换发布，避免半条 JSON 记录被当作有效结果。写入失败时保留原日志并调查原因，不手工拼接或修补不完整行。
- `events.jsonl.lock` 包含持锁 PID、创建时间、run_id 和日志路径，供故障排查。若锁文件残留，先核实 PID/主机/进程及共享存储状态；不能仅凭锁文件年龄或 PID 不存在就自动删除。确认无活动写入者后，才可按项目运维约定清理陈旧锁并重试。
- 每个正式执行的 case/step/attempt 使用独立的 `execution-state.json` 生命周期台账，按 [执行生命周期](references/execution-lifecycle.md) 记录 `PENDING → RUNNING → ...`。它描述 Agent 执行过程，不代表业务 PASS/FAIL；只有对应观察事件成功追加后才能标记 `OBSERVATION_RECORDED`。
- `PENDING` 只登记计划与 attempt，不执行业务动作；阻塞和移交步骤也先登记，再记录未执行原因。它们不得进入 `RUNNING`；有对应的已校验 BLOCK/NOT RUN 事件时，可从 `PENDING` 转为 `OBSERVATION_RECORDED`。没有业务事件时分别结束为 `BLOCKED`/`NOT RUN`。
- `execution-state.json` 及其 `.lock` 必须使用独立路径，不能覆盖 manifest、原始用例源、assessment、`events.jsonl` 或这些文件的锁；CLI 会拒绝此类路径冲突。
- 若执行计划有 `plan_digest`，每个 attempt 从 `PENDING` 起绑定该摘要；同一 attempt 不得切换计划修订。计划发生变化时，先妥善结束旧 attempt，再用新 attempt 绑定新修订；不得将旧观察改绑到新计划。
- 从 `RUNNING` 标记 `OBSERVATION_RECORDED` 时，reason 必须以 `event_recorded:` 开头；从 `RECONCILING` 完成核实并记录时以 `verified_and_recorded:` 开头。无法确定副作用是否发生时保持 `OUTCOME_UNKNOWN`，不得用 `BLOCKED` 结束未知写入核实。
- 写入结果未知时必须转为 `OUTCOME_UNKNOWN`，随后进入 `RECONCILING`。未经权威查询确认不得新建 attempt；只有 `confirmed_not_committed:` 或 `idempotent_retry:` 有依据时才允许从核实状态恢复执行。新 attempt 必须从 `PENDING` 开始，前一 attempt 必须已终结。
- 记录文件原子写入不等于业务动作原子化。创建/更新请求结果未知时仍先查询实际状态，禁止盲目重试。
- 前置数据创建必须先持久化 `creation_pending` 写前意图，再发业务写请求。请求超时后保留意图，续跑必须使用按场景别名/唯一键及意图ID精确定位的查询；禁止用无作用域列表或第一条结果恢复。唯一匹配对象经验证后转为 `verified`；零条或多条匹配均保持阻塞，不自动再次创建。创建返回对象但验证失败时保留实际 ID，标记 `verification_pending`。


## 智能决策：感知 → 分析 → 决策

正式执行中的异常、失败和中断恢复，按 [智能决策分层架构](references/intelligent-decision-architecture.md) 协同处理，并以 [智能决策规则](references/intelligent-decision.md) 为准。保持单 Skill：本文件负责 Agent 编排；现有 UI/API 工具负责测试执行；运行记录层负责计划、事件、生命周期与证据校验；决策包负责感知、分析和策略；恢复层只生成可审阅建议，不自动执行。

1. **感知**：以 run/case/step/attempt 为边界，读取当前生命周期、业务观察、页面/API/环境信号、证据引用、操作副作用状态、授权和依赖状态。先记录事实，不把超时直接解释为失败或未提交。
2. **分析**：形成一个或多个根因假设，列明支持证据、来源独立性、置信度和缺失证据。证据不足或多个解释接近时明确保留未知，不强行归因。
3. **决策**：输出 CONTINUE、RECONCILE、RETRY_ONCE、BLOCK、INVESTIGATE、HUMAN_REVIEW 或 STOP，并解释依据及核验要求。决策建议不是执行授权。
4. **闭环**：获准动作执行后重新感知，按原始预期记录实际观察；不得因恢复动作成功而把原 FAIL 改成 PASS。

安全优先级：授权/用例完整性异常先 STOP；未知写入先 RECONCILE；数据/环境依赖不足先 BLOCK；有产品缺陷证据保留 FAIL 并人工复核；只有确认未产生副作用或明确幂等、且尚未重试时，才考虑一次受控重试。任何分支都不得改写原用例或放宽预期。

### 性能与响应速度（硬性设计要求）

- 默认采用快速路径：已校验事实直接进入确定性决策，不对每个正常步骤额外执行深度根因推理、全量日志扫描或重复截图/接口采集。
- 感知、分析、决策各阶段只执行一次；优先复用当前 run/step 已采集且仍有效的证据。不得为缓存而跨 run、case、step 或 attempt 混用证据。
- 仅在证据不足、多个根因假设竞争或高风险异常时扩大分析范围；先说明缺失证据，再按需深挖。不要将复杂分析默认施加到全部用例。
- 只读且互不依赖的采集可并行；共享日志、生命周期台账、准备数据及业务写操作必须遵守单写入者、幂等和顺序约束。
- 性能目标以同环境基准测量：纯 Python 决策流水线 P95 目标不超过 1 秒；启用决策带来的正常路径额外耗时目标不超过 5%。这些是待基准验证的工程目标，不得在没有实测数据时宣称达标。
- 先以结构性检查防止重复阶段调用；基线稳定后再启用绝对耗时门禁。性能优化不得跳过证据归属、生命周期、授权、未知写入对账或原始用例校验。
- 达到分析时间预算时停止扩大分析，输出已验证事实、当前安全决策和待补证据；不得因超时自动重试或降低安全等级。

- Token 成本与延迟同为性能预算：正常路径不为每个步骤单独发起重复的深度推理；优先在一次紧凑上下文中完成当前步骤所需判断，相关只读观察可在不丢失 case/step/attempt 归属的前提下批量整理。
- 上下文采用“必要事实 + 证据索引 + 有限原文片段”：先传状态、关键字段、失败摘要、证据路径/摘要及与当前假设直接相关的片段；仅在证据不足或结论冲突时按需展开原始日志、trace、DOM 或截图。不得把整份历史日志、整页 DOM、重复截图或完整历史对话默认塞入每轮上下文。
- 同一 run 内可复用已验证的短摘要与证据索引，但每次引用必须保留来源、时间/attempt 和关联对象；状态变化、计划修订或 attempt 变化时重新核实，禁止复用过期结论。
- 输出默认结构化且简洁：结论、关键依据、风险/缺口、下一步；不重复抄写输入、完整日志或规则全文。需要审计时提供可追溯引用，不以省 Token 为由省略必要证据。
- 复杂分析按需升级：FAST 使用规则和最小上下文；STANDARD 只补充与异常直接相关的证据；DEEP 才读取更大范围材料或执行多轮假设比较。升级必须说明触发原因和新增证据价值；若没有新增证据，不重复调用模型。
- 记录每次运行的模型调用次数、输入/输出 Token（平台可提供时使用实际值）、估算值标记、上下文大小、阶段耗时和分析级别。平台未提供实际 Token 时只能报告估算或不可观测，不得伪称精确统计。
- Token 目标先以同一用例集建立基线，再对比正常场景平均 Token/用例、P95 Token/用例、模型调用次数及异常场景成本；目标是在保持原断言、证据质量和决策一致性的前提下持续降低成本。没有基线前不编造绝对 Token 上限或节省百分比。


详细预算、测量口径和实现约束见 [智能决策分层架构](references/intelligent-decision-architecture.md)。

真实运行时优先使用 `scripts/intelligent_decision_adapter.py`，从已校验的 manifest、assessment、events.jsonl 和 execution-state 台账读取指定 run/case/step/attempt，输出带 plan_digest 的决策结果。示例：

```powershell
python scripts/intelligent_decision_adapter.py --manifest work/manifest.json --assessment work/assessment.json --events work/events.jsonl --lifecycle work/execution-state.json --case-id TC-001 --step 1 --attempt 1 --authorization-valid --dependencies-ready
```

授权和依赖确认必须基于本次真实上下文显式提供；缺省时按不安全处理。失败事件若没有明确副作用分类，按 unknown 先对账；事件与生命周期尚未对齐或计划摘要冲突时停止决策。重试必须同时具备 FAIL 结论、该根因直接关联的证据，以及副作用未发生或明确幂等的依据；不得仅凭全局存在证据就重试。适配器只读，不修复或改写运行记录，也不执行建议动作。置信度是可解释启发式排序，不是概率。经验库、在线学习和专用模型训练尚未实现，不得宣称已经具备深度学习能力。

## 执行

### 固定基线与准备

1. `prepare` 保存用例源摘要、目标及角色，任务数据放 `work/`，交付物放 `outputs/` 或用户指定位置，不写入安装目录。
2. 按适配分析构建 `assessment.json`，运行 `assess` 后执行 `execute` 范围。保留原用例顺序供追溯，业务依赖和共用资源串行推进；不适合的步骤保持 NOT RUN 并给移交建议，缺条件的步骤记 BLOCK。
3. 建立角色/状态/关系 → 授权创建入口 → 实际对象 → 使用用例的清单。数据保留/清理遵循本次要求；人工核对需要保留对象、最终状态和查找路径。删除/移除用例仍只针对指定本轮样本执行，不能因保留要求跳过被测步骤。
4. 优先复用项目的客户端、会话与数据准备脚本。探索验证后的稳定前置能力提取到项目公共层，按“查找 → 必要创建 → 验证 → 台账”组织，避免每个用例复制登录、造数和清理代码；具体约束见 [数据准备](references/data-preparation.md)。未核实的端点不能包装成可调用公共能力，不为执行单次任务强制重建框架。

### 选择执行通道

- Web UI 优先当前可用的 Playwright MCP；读取真实工具签名。不可用时说明原因并使用可用的 Playwright CLI/项目 runner，沿用依赖；操作细则见 [Playwright UI](references/playwright-ui.md)。失效 ref 重新观察，不猜编号；异步结果核实本次加载完成。
- API 优先项目现有 API 测试客户端或 Playwright `APIRequestContext`，也可用当前可用的合适 HTTP 客户端。按 [API 执行](references/api-execution.md) 核对契约、认证、请求、响应与业务结果。API-only 无需打开浏览器，不强制截图。
- 选定层级无可用通道时阻塞该范围；不因为换层容易就静默改成其他层。生成了脚本或报告工具运行成功，都不等于业务用例已执行。

### 逐步观察与记录

每例核实前提并建立符合计划的起点，按选定层操作一步、核对预期并即时落盘。UI 保存/创建后核对列表、详情或刷新后的最终状态；API 不只看 HTTP 200，要核对契约、业务码、内容及必要的后续状态。

用 `transition --ledger <execution-state.json> --manifest <manifest.json> --assessment <assessment.json> --run-id <run> --case-id <用例> --step <步骤> --attempt <次数> --state <状态> --reason <依据>` 更新执行生命周期；标记 `OBSERVATION_RECORDED` 时还必须提供 `--events <events.jsonl>`，并由工具校验准确匹配的已落盘事件；用 `state --ledger <execution-state.json> --manifest <manifest.json> --run-id <run>` 查看当前状态；中断恢复后优先用 `resume --ledger <execution-state.json> --manifest <manifest.json> --events <events.jsonl> --assessment <assessment.json>` 对账并生成逐步骤安全续跑建议；该命令不会自动执行或重试业务动作。对账只使用通过结果契约校验的事件，不会猜测未知业务结果。再用 `append --assessment <计划> --input <UTF-8 JSON>` 追加业务观察事件，记录原预期检查、分层实际观察和证据；工具绑定计划版本及证据摘要，见 [结果契约](references/results.md)。组合步骤的必要UI/API检查各自可追溯，综合证据可共享；观察标志不能代替实际断言。不要按换行机械拆预期或新增无来源检查。

判定区分业务含义与精确展示要求；语义等价且有来源依据时，展示差异记 observation；预期不明影响判断时 BLOCK，不能擅自改断言或扩成多条已确认产品缺陷。

失败先留证据，再停止依赖动作，其他独立步骤继续。定位/瞬态问题仅在确认前次操作未生效、或操作具备明确幂等性且不会产生重复副作用时，才作一次有依据的恢复重试。结果未知的业务写入先查询并核实；不能证明未提交时保持待核实，不重放请求。重新执行已判定步骤用新 attempt。共享一次观察时记录 shared_observation_id 及各例前提，不能称为多次独立执行。

执行中回看BLOCK/NOT RUN，补齐可恢复条件并续跑；缺脚本时继续用可用交互通道。收尾前逐项说明未测原因、具体依赖/缺失条件、下一步及责任角色，不能只写“未执行”。已有判定的步骤不借计划修订重新解释；补齐未执行步骤条件可建立新修订，旧事件保持旧计划引用。源、目标环境或原预期实质变化时建立关联新run。

## 汇总与交付

- 使用生命周期台账的运行先执行 `validate --lifecycle <execution-state.json>`；用 `review-template --lifecycle <execution-state.json>` 获取绑定当前观察的草稿，由Agent填写质量判断和未测归因，再用 `report --review <评审> --lifecycle <execution-state.json> --final` 生成收尾报告。正式收尾会拒绝未知、进行中或当前 attempt 未跟踪的步骤。阶段报告始终可生成；未补质量判断或未解释未测项时明确“尚未收尾”，用户停止则用 `--stopped`，不能为收尾强行越界执行。HTML/Markdown/JSON使用同一结果源，**用例名称为“原用例编号 + 原用例标题”**。已有pytest项目可沿用pytest-html，报告渲染不重放业务。详见 [质量报告](references/quality-report.md)。
- Excel 按宿主要求选择 `--workbook-mode plan` 或内置简单 `copy`，完成结果回填副本，不覆盖原件。plan 仍为待生成 Excel，不能称为已交付。保留编号、预期、行列/sheet 顺序、筛选、冻结、验证及无关样式，新增备注不裁切。
- 用例与步骤分别统计 PASS / FAIL / BLOCK / NOT RUN；refer 属于 NOT RUN。汇总FAIL优先、再BLOCK、全部PASS才通过。通过率=PASS/(PASS+FAIL)；“用例已有结论比例”以纳入用例为分母，“步骤已判定比例”以纳入步骤为分母，二者分开显示；无分母为N/A。首步失败不代表整例各步骤充分执行，未测/移交不隐藏。
- 按已知根因合并发现，区分产品偏差、口径不明、工具/数据/环境问题。列出适配结论、实际执行层、未测范围、建议负责人、必要验证动作和保留测试数据；不宣称跨层全覆盖。
- 默认本地交付可审核的 HTML 报告、必要脱敏证据及 Excel 执行副本。通过率只是已判定范围的结果，质量评估需同时考虑风险、未测范围、断言依据和证据充分性，不自动评分或宣称发布准入。工单、在线回填、发消息和代码提交遵循用户实际授权。源码/环境改变时新建 run，复测保留旧 attempt，不混用旧 PASS。 技能本身的 9.5/10 发布门槛不同于单次测试报告：必须分别完成 Codex 与 Claude Code 的 13 项隔离行为评测，并通过 `python scripts/evaluate_agent_behavior.py --scorecard <scorecard.json>`；缺少任一 Agent 的完整证据时状态为 NOT EVALUATED。

## 公共内容与项目隐私

公共skill只保留通用方法、辅助工具和明确的合成示例；真实项目资料不随skill、README、示例或提交历史发布。私有事件留work，报告通过字段投影与常见敏感字段处理产生可交付副本，并复制获选证据为相对链接；认证状态不导出。证据原始摘要和脱敏副本摘要分别保留。自动检查不保证全部隐私安全，交付前实际审阅截图、个人信息和业务敏感内容；二进制trace另行审阅，不能整包上传。

## 按需参考

- [执行适配分析](references/execution-suitability.md)：执行/移交决策、场景示例和计划结构；每次新任务先读。
- [项目熟悉与复用](references/project-onboarding.md)：首次理解项目、增量探索与公共层组织。
- [质量报告](references/quality-report.md)：完整用例展示、质量评估依据、HTML与pytest-html衔接。
- [公共能力契约](references/capability-contract.md)：可选能力描述和通用查找/创建/验证入口；先复用项目已有实现。
- [行为验证](references/behavior-validation.md)：隔离合成场景包、Codex/Claude独立评测及9.5/10验收门槛，区分工具验证与Agent实际判断。
- [智能决策分层架构](references/intelligent-decision-architecture.md)：执行、证据、决策与恢复建议的职责边界。
- [智能决策规则](references/intelligent-decision.md)：感知输入、根因分析、证据置信度、安全决策及后续迭代路线。
- [接入与命令](references/case-intake.md)：源格式、assess/append/validate/report 与回填限制。
- [API 执行](references/api-execution.md)：独立 API/组合验证的契约、认证和证据。
- [Playwright UI](references/playwright-ui.md)、[数据准备](references/data-preparation.md)、[结果契约](references/results.md)：按实际执行层及阶段读取。

# 面向测试人员的质量报告

目标是让审核者快速看懂“执行了多少、发现什么、哪些尚未验证、依据是否充分、下一步应做什么”。质量结论由AI Agent结合原用例、实际观察和风险提出；框架只提供可核对的记录与统计。

## 收尾与质量判断输入

先用`review-template`从当前manifest/assessment/events生成草稿，Agent填写summary和需要的findings、remaining_risks、evidence_limits、manual_checks、retest_scope。每项使用description与refs指向真实case_id/step，禁止虚构缺陷或发布批准。新观察追加后observations_digest改变，旧评审失效，必须基于最新事实更新。

未判定步骤在open_items中解释具体原因、category、owner、next_action；依赖前步时用blocked_by引用实际步骤。只写“未执行/未测”不足以收尾。示例均为合成格式，不代表观察：

```json
{
  "schema_version": 1,
  "run_id": "sample-run",
  "observations_digest": "由review-template生成，Agent不自行编造",
  "summary": "本轮已完成主链路观察；依赖环境仍有缺口，建议补齐后复测。",
  "findings": [], "remaining_risks": [], "evidence_limits": [], "manual_checks": [], "retest_scope": [],
  "open_items": [{
    "description": "前一步保存失败，后续详情验证尚未具备起点",
    "refs": [{"case_id": "TC-001", "step": 2}],
    "category": "dependency", "owner": "当前测试Agent", "next_action": "保存问题修复后复测关联链路",
    "blocked_by": {"case_id": "TC-001", "step": 1}
  }]
}
```

`report --review <文件> --lifecycle <execution-state.json> --final`请求收尾，不强迫所有用例通过或越权执行。启用生命周期台账时，报告会单独展示执行状态与业务结论；存在PENDING/RUNNING/OUTCOME_UNKNOWN/RECONCILING或当前case attempt未跟踪步骤时拒绝正式收尾。状态：running为阶段报告；incomplete为尚缺评审/未测归因；finished为全步骤已有判定且评审已补齐；finished_with_gaps为未测原因已明确的带缺口收尾；--stopped单列用户停止。finished不代表全部PASS、发布准入或需求全覆盖。

## HTML优先展示

- 全部纳入原用例，名称为“用例编号 + 原用例标题”；保留原文，不能用函数名替代。按状态/编号/标题筛选，展开查看步骤动作、原预期、实际、执行层及证据。
- 用例/步骤分别展示总量与PASS/FAIL/BLOCK/NOT RUN。通过率=PASS/(PASS+FAIL)；用例已有结论比例以全部纳入用例为分母，步骤已判定比例以全部纳入步骤为分母；无分母为N/A。首步失败后整例已有结论不代表全部步骤执行。
- 失败现象、影响范围、已知失败分组与复测历史；展示差异/预期歧义与已确认产品失败分开。没有依据的根因、严重程度或缺陷工单不补写。
- BLOCK和NOT RUN的具体原因、受影响范围、可补条件/移交建议；被排除范围单列。没有脚本的原用例不能从报告消失，也不能用框架自检填PASS。
- 环境/角色别名、来源摘要、实际执行层、数据准备与保留清单；有可核实版本时记录，不把checkout版本当已部署版本。UI步骤保留真实页面证据，API保留请求/响应与断言必要片段，组合步骤两者齐全。

主报告应补充需要人工判断的剩余风险、证据/断言限制和建议复测范围。仅已有用例执行不能证明需求覆盖完整；缺乏需求映射时不计算需求覆盖率，不生成无依据的质量评分、节省工时或上线结论。

## 统一结果来源

`report`从相同的manifest、assessment与events生成；使用生命周期台账的运行还应传入`--lifecycle`，避免较早attempt的PASS掩盖当前未完成或未知状态。execution-report.html、Markdown和JSON，统计只使用最新attempt，历史仍可审阅。HTML不访问被测服务，也不产生新业务观察；内置版无需额外HTML依赖。

项目已使用pytest时可沿用pytest-html：脚本记录与Agent交互观察汇总到相同的原用例集合，再生成主报告。pytest函数数/通过数不代表原用例充分执行，skipped要在业务状态上区分BLOCK与NOT RUN。渲染已有观察需明确是报告步骤，不将它称为又执行了一轮业务。图像/响应只收集本轮必要的脱敏片段。

内置HTML包含展开、搜索与状态筛选；本地引用的PNG/JPEG可嵌入，其他证据按本地链接/文本显示。使用bundle交付时检查链接在包内有效，缺失/过大证据的限制如实说明。pytest-html可按项目约定生成自包含文件；不因HTML已生成就宣称证据已脱敏或业务已通过。

报告先展示Agent质量判断、未测归因与后续动作，再展示分母、模块/优先级分布和全部原用例。输出为私有事件的交付投影：data只保留公开台账字段，常见嵌套敏感字段/文本与个人路径处理，认证状态排除，引用证据复制为脱敏相对链接。原始证据摘要与导出副本摘要分别记录；export-check.json明确自动处理和仍待人工核实范围。当前不自动导出二进制trace，需单独审阅后交付。

## 提交前核对

核对原用例总量与标题、选中/排除范围、各状态分母、所有步骤和最新attempt；抽查PASS/FAIL/BLOCK/NOT RUN及复测的证据展示。打开HTML确认中文、长文本、筛选与证据可用。Excel回填计划仍是pending，不能在报告中写已交付执行副本。

公共skill与公开README不得包含项目实际输入或报告。面向项目授权审核者的报告可以包含所需测试事实，但凭据、个人信息和敏感响应先脱敏；认证状态不作为证据打包。发布只包含通用源码、文档及合成测试，审查当前差异与提交历史。

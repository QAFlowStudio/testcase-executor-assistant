# 公共前置能力的轻量契约

先检索项目已有客户端、登录、对象创建/关联脚本；优先沿用，不强制换框架。能力描述留在项目测试目录，公共skill只有结构与合成示例。

```json
{
  "schema_version": 1,
  "id": "synthetic-group-ready",
  "purpose": "准备符合场景状态的合成分组",
  "entrypoint": "support/preparation/groups.py:ensure_ready_group",
  "source_ref": "项目内契约/源码位置（项目内填写）",
  "required_roles": ["已授权测试角色"],
  "dependencies": [],
  "inputs": ["场景别名", "所需状态与关系"],
  "outputs": ["实际对象ID", "已验证状态", "本轮创建标志"],
  "retention_policy": "按任务保留；不自动删除",
  "verification_status": "sandbox_verified",
  "verified_version": "synthetic-fixture-v1",
  "verification_ref": "项目内验证记录引用"
}
```

`source_only`仅表示读过源码，不能声称已验证的可复用能力；`sandbox_verified`表示隔离场景验证；`target_verified`表示当前授权目标验证。后续复用仍检查实际角色、契约/版本、对象状态和关系；验证标志不自动授予写权限。

共用流程：按场景别名查询 → 验证已有对象 → 缺数据且获授权时创建一次 → 核实状态/关系 → 登记实际ID、创建标志、影响用例和保留决定。写入超时必须通过精确绑定场景别名/业务唯一键与意图ID的查询进行恢复；禁止用无作用域查询或列表第一项代替。查询结果必须唯一，零条或多条均保持待核实，不自动再次创建。旧别名对象丢失、状态错误或关系不符时明确处理，不能悄悄换对象。创建返回对象但验证失败仍保留台账。

缺少共用实现时可参考`scripts/capability_support.py`的`ensure_object`，传入已核实的find/create/verify、项目persist回调；find 必须接收 `alias` 与可选 `known_id`，每次查询都限定在该场景别名内，以及用于待处理写入的精确reconcile回调（按alias、intent_id和case_ids定位唯一对象）；persist 必须在返回前完成可靠持久化，确保创建请求发出前意图已落盘。调用方还必须串行化同一执行上下文/场景别名的准备操作，或在业务系统使用可验证的幂等键；该辅助函数本身不提供跨进程锁或并发去重。不会猜接口、主动登录、清理数据或记录业务PASS。已有等价实现直接使用，不复制一份长期维护。

提取前临时探索放work；提取后用能力ID和公共入口引用，标记旧脚本已替代。公共层不按TC编号分支，不存真实账号、端点、对象ID或会话；项目专有事实始终只在项目内维护。

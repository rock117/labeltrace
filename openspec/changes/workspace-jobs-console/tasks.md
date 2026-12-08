## 1. Schema & enqueue

- [x] 1.1 `jobs` 增加 `project_id` / `created_by` / `cancel_requested`；更新模型注释 + Alembic
- [x] 1.2 `JobService.enqueue` 接受并写入归属；各业务 enqueue 调用点传入 project_id/created_by
- [x] 1.3 Pg claim：跳过 cancelled；支持 cancel_requested 协作收尾

## 2. 工作区 API & UI

- [x] 2.1 `GET /v1/projects/{id}/jobs` 分页筛选 + 成员校验
- [x] 2.2 详情 / cancel / retry；pytest 覆盖权限与状态机
- [x] 2.3 工作区侧栏「任务」+ JobsPage（`can_manage` 严控操作）

## 3. 超管 API & UI

- [x] 3.1 `GET/POST /v1/admin/jobs*`（全站列表/取消/重试）；非超管 403；pytest
- [x] 3.2 后台导航「任务」+ JobsPanel

## 4. Docs

- [x] 4.1 `docs/jobs.md` 与指南（工作区）
- [x] 4.2 补超管任务台一句

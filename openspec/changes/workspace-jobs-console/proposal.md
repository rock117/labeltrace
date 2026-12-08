## Why

后台长任务（抽帧、入库、训练、推测、批量预标等）已入 `jobs` 队，但成员只能在各业务页零散轮询，无法按项目集中查看进度、运行时长，也无法按权限取消或重试。平台超管也需要全站视角排查卡住/失败任务。需要**工作区级任务中心**（按项目角色严控）+ **超管全站任务台**。

## What Changes

- `jobs` 表显式增加 `project_id`、`created_by`、`cancel_requested`（禁止从 payload 猜归属）。
- `JobService.enqueue` 入队时写入归属；claim 前尊重取消。
- 项目内 API：分页列表/筛选、详情、取消、重试（重试=新 job）；取消/重试仅发起人或 owner。
- 工作区侧栏「任务」页：严格按 `can_manage` / 角色展示操作。
- 超管 API + 后台「任务」页：跨项目（含无归属历史行）列表、取消、重试。

## Capabilities

### New Capabilities

- `workspace-jobs`: 工作区任务中心的归属、列表、取消与重试契约
- `admin-jobs`: 平台超管全站任务台契约

### Modified Capabilities

- （无强制改既有 capability 文件名；jobs 入队行为在 design 中约定）

## Impact

- 后端：`jobs` 模型 + 迁移；`JobService` / `PgJobBackend`；项目 jobs API；`/v1/admin/jobs*`
- 前端：工作区 `/jobs`；超管 `/admin/jobs`
- 文档：`docs/guides` / `docs/jobs.md`

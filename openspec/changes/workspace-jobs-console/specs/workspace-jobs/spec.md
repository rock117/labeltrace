# Spec Delta：workspace-jobs

## Purpose

为项目成员提供按归属与角色管理的工作区后台任务中心：查看进度与时长，并取消或重试有权管理的任务。

## ADDED Requirements

### Requirement: 任务归属字段
系统 MUST 在创建 `jobs` 行时写入显式 `project_id` 与 `created_by`（工作区入队路径）；MUST NOT 仅从 payload 猜测归属来做权限结论。

#### Scenario: 入队写入归属
- **WHEN** 用户在某项目内发起抽帧/入库/训练等并入队
- **THEN** 对应 `jobs` 行含该 `project_id` 与发起者 `created_by`

### Requirement: 项目任务列表
登录且为项目成员的用户 MUST 能分页列出本项目 `project_id` 匹配的任务（含 status、job_type、progress、时间戳）；可按 status / job_type / 仅自己发起筛选。非成员 MUST 403。

#### Scenario: 成员拉本项目任务
- **WHEN** 项目成员请求本项目任务列表
- **THEN** 仅返回该项目任务；含 total/limit/offset

#### Scenario: 非成员拒绝
- **WHEN** 非成员请求某项目任务列表
- **THEN** 403

### Requirement: 取消任务
发起人或项目 owner MUST 能取消本项目内 pending、paused 或 running 任务。pending/paused MUST 立即变为 cancelled；running MUST 设置取消请求并在协作点结束后变为 cancelled。cancelled 为终态，MUST NOT 再恢复续跑。无权限 MUST 403。

#### Scenario: 取消 pending
- **WHEN** 发起人取消 pending 任务
- **THEN** status=cancelled 且不再被执行

#### Scenario: 取消已暂停任务
- **WHEN** 发起人取消 status=paused 的任务
- **THEN** status=cancelled；不可再点「恢复」

#### Scenario: 无权限取消他人任务
- **WHEN** annotator 尝试取消同项目他人任务
- **THEN** 403

### Requirement: 暂停与手动恢复
对可暂停类型（至少 `assist_batch`；亦可含 `model_train`），发起人或 owner MUST 能对 running 任务请求暂停：系统 MUST 设 `pause_requested`，handler 在条目间隙收尾为 `status=paused`。paused MUST NOT 被 worker 自动认领续跑。恢复 MUST 为显式 API/UI 操作：同一 `job_id` 回到 pending 并续跑剩余项（跳过本 job 已成功写出的项）。进程挂掉导致租约过期时，可暂停类型 MUST 落为 paused（不得自动当 pending 重跑）。无权限 MUST 403；不支持暂停的类型 MUST 拒绝暂停。

#### Scenario: 暂停批量预标
- **WHEN** 发起人对 running 的 `assist_batch` 点「暂停」
- **THEN** 当前张结束后 status=paused；进度保留；列表可见「已暂停」与「恢复」

#### Scenario: 手动恢复剩余
- **WHEN** 用户对 paused 的 `assist_batch` 点「恢复」
- **THEN** 同一 job 变为 pending→running；已写出建议的素材被跳过，仅跑剩余

#### Scenario: 租约过期不自动续跑
- **WHEN** 可暂停类型任务 running 时 worker 进程退出且租约过期
- **THEN** 回收后 status=paused；MUST NOT 自动变为 running；须用户手动恢复

#### Scenario: 取消与暂停区分
- **WHEN** 用户对 running 任务点「取消」而非「暂停」
- **THEN** 收尾为 cancelled；不可用「恢复」续跑（仅可「重试」新建 job）

### Requirement: 重试任务
发起人或 owner MUST 能对 failed/cancelled 任务发起重试：系统 MUST 创建**新** job（拷贝 type 与 payload 及归属），MUST NOT 原地把旧行改回 pending。paused MUST 用「恢复」而非重试。

#### Scenario: 重试失败任务
- **WHEN** 发起人对 failed 任务点重试
- **THEN** 返回新 job_id 且旧行保持 failed

### Requirement: 工作区任务 UI
工作区 MUST 提供任务页：展示本项目列表、进度或时长。取消/重试/暂停/恢复入口 MUST 仅在 API 返回的 `can_manage=true` 时可用（viewer 与无权限者 MUST NOT 看到可点操作）。状态筛选 MUST 含「已暂停」。无项目上下文时 MUST 引导先选项目。

#### Scenario: 打开任务页
- **WHEN** 已选项目的成员打开侧栏「任务」
- **THEN** 可见本项目任务分页列表与筛选

#### Scenario: viewer 无管理操作
- **WHEN** viewer 打开任务页看到他人或自己的任务
- **THEN** 取消/重试/暂停/恢复按钮不可用（不展示或禁用且不可发起请求）

### Requirement: 任务详情参数
成员 MUST 能打开本项目任务详情，查看入队参数（payload）、结果摘要与时间戳。列表可不含完整 payload；详情 MUST 返回。

#### Scenario: 打开任务详情
- **WHEN** 成员在任务列表点「详情」
- **THEN** 可见该任务的 payload / result / 状态与时间

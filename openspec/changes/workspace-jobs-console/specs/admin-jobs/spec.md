# Spec Delta：admin-jobs

## Purpose

平台超管可在后台跨项目查看、取消与重试全站 `jobs`（含无项目归属的历史行），用于运维排查。

## ADDED Requirements

### Requirement: 超管任务列表
平台超管 MUST 能分页列出全站任务（含 `project_id` 为空的行），可按 status / job_type / 项目名称关键字（`project_name` 模糊匹配）/ created_by 筛选；精确 `project_id` MAY 仍作 API 兼容。产品 UI MUST 按项目名称筛选，MUST NOT 要求用户填 UUID。非超管 MUST 403。

#### Scenario: 超管拉全站任务
- **WHEN** 平台超管请求 `/v1/admin/jobs`
- **THEN** 返回分页 items/total/limit/offset，可含无 project_id 的任务

#### Scenario: 按项目名称筛选
- **WHEN** 超管以项目名称关键字筛选任务
- **THEN** 仅返回名称匹配（不区分大小写子串）的未删项目下的任务

#### Scenario: 非超管拒绝
- **WHEN** 非平台超管请求 `/v1/admin/jobs`
- **THEN** 403

### Requirement: 超管取消与重试
平台超管 MUST 能取消任意 pending/paused/running 任务，并重试 failed/cancelled 任务（新建 job）。非超管 MUST 403。

#### Scenario: 超管取消他人任务
- **WHEN** 超管取消任意项目的 pending 任务
- **THEN** status=cancelled（或 running 时 cancel_requested）

#### Scenario: 超管重试无归属任务
- **WHEN** 超管对 failed 且 project_id 为空的任务点重试
- **THEN** 返回新 job_id；旧行保持 failed

### Requirement: 超管暂停与恢复
平台超管 MUST 能对可暂停类型的 running 任务请求暂停，并对 paused 任务手动恢复（同一 job 续跑剩余）；MUST NOT 在租约回收后自动续跑可暂停类型。非超管 MUST 403。

#### Scenario: 超管暂停批量预标
- **WHEN** 超管对 running 的 `assist_batch` 点暂停
- **THEN** 协作点后 status=paused

#### Scenario: 超管手动恢复
- **WHEN** 超管对 paused 任务点恢复
- **THEN** 同一 job 重新入队 pending，续跑剩余项

### Requirement: 超管任务 UI
平台后台 MUST 提供「任务」页：全站列表、筛选、取消/重试/暂停/恢复。非超管无法进入后台。

#### Scenario: 打开超管任务页
- **WHEN** 平台超管打开后台「任务」
- **THEN** 可见全站任务分页列表与操作

#### Scenario: 超管查看任务详情
- **WHEN** 超管点「详情」
- **THEN** 可见该任务 payload、result 与状态时间

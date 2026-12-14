## Context

`jobs` 已有 status（含 cancelled）、progress、started_at/finished_at；工作区需按项目角色管控；超管需全站运维视图。

## Goals / Non-Goals

**Goals**

- 入队写入 `project_id` + `created_by`
- 工作区：本项目列表；取消/重试严格按角色（owner 全项目；annotator 仅自己；viewer 只读）
- 超管：全站分页列表（含无 `project_id` 历史行）、取消、重试任意任务
- pending/paused 立即取消；running 协作取消（`cancel_requested`）；cancelled 终态不可恢复
- 可暂停类型（`assist_batch` 等）：协作暂停 → `paused`；租约过期落 paused；**仅手动恢复**续跑剩余
- 重试 = 新 enqueue（拷 type+payload+归属）；paused 用 resume 非 retry

**Non-Goals**

- 真·暂停/断点恢复 ffmpeg（抽帧等仍仅取消）
- 改 Redis 队列
- 租约回收后自动续跑可暂停类型

## Decisions

### D1. 归属字段

- `project_id` UUID 可空（索引；逻辑对应 projects，无强 FK）
- `created_by` String 可空
- `cancel_requested` bool 默认 false
- `pause_requested` bool 默认 false；status 含 `paused`

工作区列表仅 `project_id` = 当前项目；无归属不进工作区。超管列表可查无归属行。

### D2. 工作区权限

| 操作 | annotator | owner | viewer |
|------|-----------|-------|--------|
| 列表/详情本项目 | ✓ | ✓ | ✓ 只读 |
| 取消/暂停/恢复/重试自己的 | ✓ | ✓ | ✗ |
| 取消/暂停/恢复/重试他人的 | ✗ | ✓ | ✗ |

API 返回 `can_manage`；UI MUST 仅在 `can_manage` 时展示管理操作，禁止仅靠前端角色猜测放开操作。

### D3. 超管权限

- 仅 `is_platform_admin`；非超管 MUST 403
- 可列表/详情/取消/暂停/恢复/重试全站任务（含无 project_id）
- 重试无归属任务：新 job 仍可无 `project_id`，`created_by` 记当前超管

### D4. API

```
# 工作区
GET  /v1/projects/{project_id}/jobs?status=&job_type=&mine=&limit=&offset=
GET  /v1/projects/{project_id}/jobs/{job_id}
POST /v1/projects/{project_id}/jobs/{job_id}/cancel
POST /v1/projects/{project_id}/jobs/{job_id}/pause
POST /v1/projects/{project_id}/jobs/{job_id}/resume
POST /v1/projects/{project_id}/jobs/{job_id}/retry → 201

# 超管
GET  /v1/admin/jobs?status=&job_type=&project_id=&created_by=&limit=&offset=
GET  /v1/admin/jobs/{job_id}
POST /v1/admin/jobs/{job_id}/cancel
POST /v1/admin/jobs/{job_id}/pause
POST /v1/admin/jobs/{job_id}/resume
POST /v1/admin/jobs/{job_id}/retry → 201
```

### D5. 取消协作

- pending / paused：`status=cancelled`（终态）
- running：`cancel_requested=true`；claim/收尾落 cancelled
- claim SQL：不领取 `status=cancelled` 与 `status=paused`

### D5b. 暂停与手动恢复

- 可暂停类型：`assist_batch`、`model_train`（`PAUSABLE_JOB_TYPES`）
- running → `pause_requested`；handler 条目间隙 → `paused`
- 租约过期回收可暂停类型 → 直接 `paused`，**不**自动重跑
- resume：`paused` → `pending` 同 job_id；`assist_batch` 按 `job_id` 跳过已写建议

### D6. UI

- 工作区：侧栏「任务」→ `/jobs`（暂停/恢复/取消文案区分）
- 超管：`AdminShell`「任务」→ `/admin/jobs`

## Risks

- [旧 job 无归属] → 仅超管可见
- [handler 未检查取消] → pending API 取消已稳；running 靠 claim/收尾

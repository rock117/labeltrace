## Context

已有工作区任务中心与 job 归属字段（`created_by`）。缺推送层与账户页。

## Goals / Non-Goals

**Goals**

- job 终态 → 给 `created_by` 写一条通知（succeeded / failed / cancelled）
- 顶栏铃铛：未读数、分页列表、单条/全部已读
- 账户页：用户名/注册时间/超管只读、改密、我的项目列表

**Non-Goals**

- WebSocket / SSE（P0 短轮询）
- 邮件/短信
- 头像/社交主页
- 给项目全体成员广播（仅发起人；失败通知 owner 可后续）

## Decisions

### D1. 通知表

`notifications`：一文件一表。字段：`id`、`user_id`（users.id 字符串）、`kind`、`title`、`body`、`ref` JSONB（含 `job_id`/`project_id`/`job_type`）、`read_at` 可空、`created_at`。索引：`(user_id, created_at desc)`、`(user_id) WHERE read_at IS NULL` 或等价。

账号级，**不**挂 `labeltrace.project` storage。

### D2. 写入点

`PgJobBackend._execute` 成功 / `_mark_failed` / `_mark_cancelled` 后：若 job 有 `created_by`，插入通知。短事务，失败只打日志不回滚 job 状态。

### D3. API

```
GET  /v1/me/notifications?unread=&limit=&offset=
GET  /v1/me/notifications/unread-count
POST /v1/me/notifications/{id}/read
POST /v1/me/notifications/read-all
GET  /v1/me/account          # 资料 + 项目摘要
POST /v1/me/password         # { current_password, new_password }
```

### D4. UI

- AppShell 顶栏：铃铛 + badge；下拉列表；链到任务详情/任务页
- 用户 chip 菜单：个人资料 → `/account`；超管仍可进后台

### D5. 与弹框关系

标注台批量预标完成弹框保留；通知负责「人不在当场」。

## Risks

- [job 无 created_by 旧数据] → 不写通知
- [高频 job] → 每终态一条；列表分页 + 未读计数查询要轻

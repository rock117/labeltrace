# 后台任务（JobBackend）

抽帧、导出等长任务**必须**经 `JobService.enqueue`，禁止业务代码直接起线程或调 subprocess。

## P0：`JOB_BACKEND=pg`

- 配置：`JOB_BACKEND=pg`（默认）。
- 队列与状态：PostgreSQL `jobs` 表；消费者用 `FOR UPDATE SKIP LOCKED` 抢任务，并写 `locked_by` / `lease_until`。
- 部署：api 同容器内跑 poller（可不拆 worker）；**不用 Redis**。
- HTTP：`POST /api/v1/jobs` 立即返回 `job_id`；`GET /api/v1/jobs/{id}` 轮询。
- 失败：`status=failed` + `error_message`，并打 error 日志（含 `job_id` / `job_type`）。
- 归属：工作区入队写入 `project_id` + `created_by`；成员在侧栏「任务」用
  `GET/POST /api/v1/projects/{id}/jobs…` 列表、取消、暂停/恢复、重试（重试=新 job）。
  权限：owner 管本项目全部；annotator 仅自己发起的；viewer 只读（以 `can_manage` 为准）。
- 超管：`/api/v1/admin/jobs…` 全站列表（含无归属）；后台「任务」页可取消/暂停/恢复/重试。
- 取消：pending/paused 立即 `cancelled`（终态，不可恢复）；running 置 `cancel_requested`，收尾落 cancelled。
- 暂停/恢复（`assist_batch` 等）：running 置 `pause_requested` → `paused`；租约过期对可暂停类型也落 `paused`，**不自动续跑**；须点「恢复」同 job 续跑剩余（批量预标按本 job 已写建议跳过）。
- 通知：job 终态（succeeded/failed/cancelled）且有 `created_by` 时写入 `notifications`；`paused` 不发终态通知。

## 日后：独立 worker（仍可用 pg）

1. 同一套 `handlers`；worker 进程/容器只跑 `PgJobBackend` 消费者。
2. api 仅 `enqueue`（INSERT pending）。
3. Compose 增加 `worker` 服务即可，不必先上 Redis。

## 可选：`JOB_BACKEND=redis`

队列压力或已有 Redis 基建时再实现 `RedisQueueJobBackend`；**状态仍以 `jobs` 表为准**，业务代码不改。

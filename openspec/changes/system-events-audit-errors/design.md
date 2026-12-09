# Design: 系统事件落库

## Goals

1. 管理端能**快速定位**：谁、何时、在哪个项目、对什么资源、做了什么 / 错在哪。
2. 与 D11 文件日志、`jobs` 后台任务分工清晰，不互相替代。
3. 写入不得拖垮主路径；库表可分页、可清理。

## Decisions

### D1. 单表双 kind

表名 `system_events`。`kind` ∈ {`audit`, `error`}。同一管理端列表用 kind 筛选，避免两套 UI/API。

产品文案：**系统日志**（勿称「任务」，以免与后台任务 Job、YOLO 任务类型混淆）。

### D2. 字段（定位优先）

| 字段 | 用途 |
|------|------|
| `id` UUID | 主键 |
| `occurred_at` timestamptz | 发生时间；列表默认倒序 |
| `kind` | audit / error |
| `level` | info / warning / error（error 类至少 warning） |
| `actor_user_id` | 操作者；系统任务可空 |
| `project_id` | 项目域可空（平台级为空） |
| `action` | 稳定码，如 `dataset.create`、`http.500`、`job.failed` |
| `resource_type` / `resource_id` | 主资源 |
| `outcome` | succeeded / failed / denied |
| `request_id` | 串 D11 请求日志 |
| `job_id` | 串 `jobs`（error 常见） |
| `http_method` / `http_path` / `http_status` | 请求上下文（有则填） |
| `summary` | **列表主文案**（中文短句，人可读） |
| `detail` JSONB | 追因：关键参数摘要、错误 type/message、截断 stack（≤8KB）；禁密码/token |

索引：`(occurred_at DESC)`；`(kind, occurred_at)`；`(actor_user_id, occurred_at)`；`(project_id, occurred_at)`；`(action, occurred_at)`；`(request_id)` 可选。

一文件一表；表/列注释完整；Alembic 含 COMMENT。

### D3. 记什么 / 不记什么

**MUST 记（audit）**：关键写成功——创建/删/重命名资源、导入导出启动、成员分配、发版、权限/禁用相关、服务器加载启动等。`summary` 须含对象名或 id 片段，使不点开也能辨认。

**MUST 记（error）**：未处理 HTTP 500；Job 终态 `failed`（带 `job_id`、error_message 摘要）。

**MAY 记**：敏感路径 4xx（如无权限删库）；后续前端客户端错误（限流）。

**MUST NOT 记**：浏览型 GET 全量；`logger.debug/info` 噪音；密码、完整会话 token、对象存储密钥；**标注草稿高频保存**（`PUT …/annotation` 且仍为 `draft`）——只记状态推进（交审/就绪/审核通过/驳回/批量提交草稿）。

### D4. 写入方式

- 领域侧：`record_audit(...)` / `record_error(...)` 短会话 INSERT。
- HTTP 500：在现有 `unhandled_error_handler`（及对等路径）调用 `record_error`。
- Job failed：handler/终态更新处调用 `record_error`。
- **尽力而为**：事件写失败 → `logger.exception`；**不**回滚已成功业务；**不**把失败伪装成未发生。
- 禁止在持有长业务 Session 期间插事件却不提交导致池占用；用独立短 Session 或同请求末尾短提交。

### D5. 管理端 API / UI

- `GET /api/v1/admin/system-events?kind=&q=&actor=&project=&action=&from=&to=&limit=&offset=` → `{ items, total, limit, offset }`（D14）。`project` 按项目**名称**模糊匹配；可选 `project_id` 精确过滤。
- 硬删：`DELETE /admin/system-events/{id}`；`POST /admin/system-events/hard-delete`（`ids` 或 `before`+可选 `kind`）。
- 仅平台超管。
- UI：`/admin/system-events`「系统日志」，`ListPager`；筛选改完后点「搜索」再请求；行展示时间、kind、summary、用户、项目名、`request_id`；支持单条/所选/按时间硬删除。

### D6. 保留期

P0：管理端「按时间清理」（`before`）硬删过期行；默认建议保留约 90 天由超管手工触发。

## 与现有层边界

```
system_events DB  → 管理端可查：操作 + 关键错误
logger (D11)      → 全量运维日志，排栈与本地 grep
jobs              → 异步作业状态机；error 事件引用 job_id
```

## Risks

- 挂点不全 → 用 rule + tasks 清单强制关键路径；漏记视为未完成。
- 表膨胀 → 分页 + 保留期；禁止把整包请求体写入 detail。

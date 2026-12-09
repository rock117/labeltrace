# Proposal: 系统事件（操作审计 + 关键错误）落库可查

## Why

超管与排障需要回答两件事：**谁做了什么**、**失败时为什么**。现有 D11 结构化日志只适合运维文件/控制台，`jobs` 只覆盖异步作业状态，管理端没有可筛选的操作/错误流水。需要把「操作审计」与「关键错误」持久化到数据库，并在后台快速定位。

## What Changes

- 新增表 **`system_events`**：统一存放 `kind=audit`（操作）与 `kind=error`（错误）；字段以「列表一眼能定位 + 点开能追因」为准。
- **写路径**：关键写操作成功 → audit；HTTP 未处理 500、Job failed → error。写库失败不得掩盖主业务结果，但 MUST 打 logger。
- **不入库**：全量 GET、debug/`logger.info` 噪音、密码与完整 token。
- **管理端**：`/admin` 增加「系统日志」分页列表（筛选 kind / 时间 / 用户 / 项目 / action / request_id）；可跳转关联后台任务。
- **工程约束**：新增 Cursor rule；行为契约以本 change 下 `specs/system-events/spec.md` 为准。

## Capabilities

### New Capabilities

- `system-events`：系统事件落库、查询与管理端展示（操作审计 + 关键错误）

### Modified Capabilities

- （无）平台管理导航增量在本 change design / tasks 中描述。

## Impact

- 后端：新模型 + Alembic 迁移；事件写入服务；异常 handler 与 job 失败路径挂点；Admin API 分页列表
- 前端：`AdminShell` 导航 + 系统日志面板（`ListPager`）
- 文档：超管指南补「系统日志」用法
- Rule：`.cursor/rules/system-events-traceability.mdc`（alwaysApply）

## Out of scope (P0)

- 前端全量产品埋点 / 页面停留热力
- 把每一条 `logger.*` 镜像进库
- 跨集群集中日志（ELK 等）
- 强制审计写与业务同事务提交（默认尽力写）

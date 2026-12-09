# Spec: system-events

## Purpose

将操作审计与关键错误持久化，供平台超管在管理端按时间与上下文快速定位「谁做了什么」与「失败原因」。

## ADDED Requirements

### Requirement: 系统事件存储

系统 SHALL 将可查询的系统事件写入表 `system_events`，每条事件 MUST 含：`kind`（`audit`|`error`）、`occurred_at`、`level`、`action`、`summary`，以及可选的 `actor_user_id`、`project_id`、`resource_type`、`resource_id`、`outcome`、`request_id`、`job_id`、HTTP 上下文字段与 `detail`（JSONB）。`summary` MUST 为人类可读短句，使列表不点开即可辨认操作对象或错误要点。`detail` MUST NOT 含密码或完整会话令牌。列表查询 MUST 分页（`limit`/`offset`/`total`）。

#### Scenario: 审计事件可按用户与项目筛选

- **WHEN** 超管以某 `actor_user_id` 与 `project_id` 查询 `kind=audit`
- **THEN** 仅返回匹配事件，按 `occurred_at` 降序，并含分页元数据

#### Scenario: 错误事件可按 request_id 定位

- **WHEN** 超管以已知 `request_id` 查询
- **THEN** 返回对应错误（或审计）事件，`detail` 含足以理解失败原因的 type/message（及可选截断堆栈）

### Requirement: 操作审计写入

系统 MUST 在关键写操作**成功完成后**写入 `kind=audit` 事件（至少覆盖：数据集/素材库/项目成员等资源的创建删除重命名、数据集导入/服务器 YOLO 加载启动、发版、版本导出启动、抽帧任务启动、用户禁用/软删类超管操作、标注**状态推进**）。`action` MUST 为稳定点分码。事件写入失败 MUST 记录 logger，且 MUST NOT 将已成功业务回滚为失败，也 MUST NOT 静默忽略（无 logger）。

标注属高频路径：系统 MUST NOT 为每一次草稿框保存写入 audit；MUST 仅在状态变化时写入（交审/就绪、审核通过、驳回、批量提交草稿）。

#### Scenario: 创建数据集产生审计

- **WHEN** 用户成功创建数据集
- **THEN** 存在一条 `kind=audit` 且 `action` 标识数据集创建，`summary` 含数据集名称或 id，`actor_user_id` 与 `project_id` 正确

#### Scenario: 标注草稿保存不产生审计

- **WHEN** 用户对某素材多次 `PUT` 标注且状态保持 `draft`
- **THEN** 不因此新增 `kind=audit` 的标注保存事件

#### Scenario: 标注审核通过产生审计

- **WHEN** 负责人成功通过某条标注审核
- **THEN** 存在一条 `kind=audit` 且 `action` 标识审核通过

### Requirement: 关键错误写入

系统 MUST 在下列情况写入 `kind=error`：未处理的 HTTP 500；后台 Job 进入 `failed`。条目 MUST 尽量带 `request_id` 和/或 `job_id`，`summary`/`detail` MUST 能指向失败原因（异常类型与消息摘要）。业务 4xx 默认可不入库；全量 `logger.info` MUST NOT 入库。

#### Scenario: 未处理异常入库

- **WHEN** 某 API 抛出未处理异常并返回 500
- **THEN** 写入 `kind=error` 事件，含 `http_status=500`、`request_id`（若有）与错误摘要

#### Scenario: Job 失败入库

- **WHEN** 某 Job 终态为 failed
- **THEN** 写入 `kind=error`，`job_id` 指向该 Job，`summary` 或 `detail` 含失败摘要

### Requirement: 管理端系统日志

平台超管 UI SHALL 提供「系统日志」页：可按 `kind`、时间范围、用户、**项目名称**、`action`、`request_id` 筛选并分页浏览；筛选条件变更后 MUST 由用户显式触发搜索（如点击「搜索」），不得在每次改输入时立即请求。非超管 MUST NOT 访问。行展示须含时间、kind、summary 及可用的用户/项目名称/`request_id`。超管 MUST 能硬删除单条、所选 id 列表，或按 `before`（可选 `kind`）批量物理删除。

#### Scenario: 超管浏览错误

- **WHEN** 超管打开系统日志并筛选 `kind=error` 后点击搜索
- **THEN** 仅见错误类事件且可翻页

#### Scenario: 按项目名称筛选

- **WHEN** 超管以项目名称片段查询
- **THEN** 仅返回 `project_id` 对应该名称匹配项目的事件

#### Scenario: 硬删除单条

- **WHEN** 超管确认物理删除某条系统事件
- **THEN** 该行自库中消失，且留下一条删除操作的 audit（若写入成功）

#### Scenario: 非超管拒绝

- **WHEN** 非平台超管请求系统事件列表 API
- **THEN** 系统拒绝（403）

## Why

协作标注里「下一步该谁动手」散落在数据集漏斗与标注台筛选中，成员打开项目后缺少统一入口。需要项目域「待办」：按角色聚合待处理事项并深链进工位，且不得与侧栏「后台任务」（机器 Job）混为一谈。

## What Changes

- 派生列表 API：`GET /v1/projects/{id}/todos`（分页；P0 三类：待我标注 / 待我审核 / 驳回待改）。
- `annotations.rejected_at`：驳回时写入，交审/就绪/通过时清空，用以区分普通草稿与驳回待改。
- 工作区侧栏「当前项目」下置顶「待办」；页内单击跳转标注台（URL 带 dataset / scope / filter）。
- 标注台支持 URL `scope` / `filter`（含 `todo_annotate`、`rejected`）还原队列。

## Capabilities

### New Capabilities

- `project-todos`：项目待办派生队列、角色可见性、深链与 UI

### Modified Capabilities

- `annotation`（bootstrap）：驳回 MUST 写 `rejected_at`；交审/就绪清除

## Impact

- 后端：`annotations` 迁移；todos 服务与 API；成员列表 `ann_status` 扩展
- 前端：`/p/:projectId/todos`、AppShell、AnnotatePage 深链
- 文档：`docs/guides` 补一句

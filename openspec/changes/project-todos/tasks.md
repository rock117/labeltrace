## 1. Spec / 数据

- [x] 撰写 `project-todos` Scenario 与 proposal
- [x] `annotations.rejected_at` 模型注释 + Alembic 迁移
- [x] 驳回写入 / 交审·就绪·通过清空 `rejected_at`

## 2. API

- [x] `GET /v1/projects/{project_id}/todos` 派生分页列表
- [x] 成员列表支持 `ann_status=todo_annotate|rejected`

## 3. UI / 文档

- [x] TodosPage + AppShell 置顶「待办」+ 路由
- [x] AnnotatePage 读 URL `scope`/`filter` 深链
- [x] guides 补待办一句

# Tasks: system-events-audit-errors

## 1. 数据模型与迁移

- [x] 1.1 新增 `backend/app/models/system_event.py`（一表一文件，表/列注释完整）
- [x] 1.2 Alembic 迁移建表 + 索引 + COMMENT；design D4 文件索引如需则更新 bootstrap design 指针（本 change 自洽即可）
- [x] 1.3 实现 `record_audit` / `record_error`（短 Session、detail 截断、禁敏感字段）

## 2. 挂点

- [x] 2.1 HTTP 未处理 500 → `record_error`（带 request_id / path / status）
- [x] 2.2 Job failed 终态 → `record_error`（带 job_id）
- [x] 2.3 关键写路径成功 → `record_audit`（数据集/库/导入/加载/发版/导出/抽帧/超管用户操作等，按 proposal 清单；标注仅状态推进）

## 3. Admin API 与 UI

- [x] 3.1 `GET /admin/system-events` 分页 + 筛选；超管鉴权
- [x] 3.2 管理端导航「系统日志」+ 列表/详情面板（ListPager）
- [x] 3.3 硬删除：单条 / 所选 ids / `before` 按时间清理

## 4. 工程与文档

- [x] 4.1 新增 `.cursor/rules/system-events-traceability.mdc`（alwaysApply）
- [x] 4.2 单测：audit 写入、500/error 写入、列表筛选分页、非超管 403
- [x] 4.3 `docs/guides/` 超管说明补系统日志用法

# Design

## Context

见 `proposal.md`。当前删除是 `db.delete` 加上大量 `ON DELETE CASCADE`。`users` 没有平台超管字段；`ADMIN_ROLES` 只是项目负责人，不能拿来当超管。业务表都在 `backend/app/models/`，一表一文件。

## Goals / Non-Goals

**Goals:**

- 每张模型表可软删、可恢复，前台查询统一 `is_deleted = 0`。
- 前台删除只改标记；后台对单行做软删、恢复、硬删。
- 硬删不靠数据库级联。

**Non-Goals:**

- 项目页里的回收站。
- 用数据库触发器级联把子行的 `is_deleted` 一起改掉。
- 把标注形状的编辑做成行级软删除。
- 启动时自动取消超管。

## Decisions

### D1. 标记用 `is_deleted` 整型

每张表三列：

- `is_deleted`：`SmallInteger`，非空，默认 `0`。`0` 未删除，`1` 已删除。前台条件就是 `is_deleted = 0`。
- `deleted_at`：可空时间。置 `1` 时写入，恢复时清空。
- `deleted_by`：可空字符串，存 `users.id`，无外键。置 `1` 时写入，恢复时清空。

不用单独的 `deleted_at IS NULL` 充当标记，避免和「必须 `is_deleted = 0`」两套判断。

表注释写明这三列。名称唯一改为部分唯一索引：只约束 `is_deleted = 0` 的行（标签、YOLO 类别、素材库同级名称）。

### D2. 前台查询走同一个条件

提供 `is_deleted == 0` 的查询条件，列表、详情、搜索、统计、任务领取、登录都使用它。连接查询里每张表都加。按 id 读到 `is_deleted = 1` 时，前台接口 404。

登录：用户 `is_deleted = 1` 视为不存在。任务领取跳过 `is_deleted = 1` 的 job。

### D3. 前台删除改标记，不改子行

一次前台删除只更新这次业务本来会 `db.delete` 的那些行的三列，在同一个事务里写完。不调用物理删除，不删 blob。

仍被未删除的数据集成员或未删除的已发版本引用的素材，以及仍被使用的类别、子树里有不能删素材的素材库，保持今天的拒绝，不改标记。

移出数据集改为把 `dataset_assets` 那一行置 `is_deleted = 1`，素材行不动。标注台保存形状仍是更新 `annotations` 内容。

### D4. 超管与后台

`users.is_platform_admin` 布尔，默认 false。`PLATFORM_ADMINS`（逗号分隔用户名）在启动时把已存在用户设为 true，不把其他人设回 false。

会话用户增加该标志。页面路由 `/admin`，接口一律在 `/api/v1/admin` 下，并校验这个标志，不看项目角色。只有超管看得到入口。

后台按表名白名单操作（只允许模型里的表，不拼接任意表名）。列表分页，可筛 `is_deleted` 为 0 或 1，有 `project_id` 的表可按项目筛。

- 软删：置 `1` 并写删除时间与删除人。
- 恢复：置 `0` 并清空；名称冲突则 409。
- 硬删：见 D5。

### D5. 硬删与外键

业务表之间现有的 `ON DELETE CASCADE` 改为 `RESTRICT`。`ON DELETE SET NULL`（如 `job_id`、模型上可空的版本/训练关联）保留。

硬删只删请求里的那一行。删除前若有外键指向它，返回 409，行不动。成功提交后再删该行对应的 BlobStore 对象；blob 失败只记日志。服务器入库的源文件不删。

超管要清掉一棵子树时，从叶子行开始逐条硬删。

### D6. 后台页面

使用现有产品壳和 light/dark，不另做未换肤管理主题。表选择、分页、软删、恢复、硬删（硬删需确认）都在这一页。硬删按钮的进行中状态只作用在该按钮上。同一页上方是用户管理：审核开关、按审核状态分页的用户列表、通过和拒绝。开关和每一行按钮的进行中状态只作用在自己的控件上。

### D7. 注册审核

`users.approval_status` 取 `approved`、`pending`、`rejected`，已有用户迁移为 `approved`。`system_settings` 全库一行，`registration_requires_approval` 默认 false。登录和其它需登录接口只放行 `approved`。关闭开关不把已有 `pending` 改成 `approved`。

## Risks / Trade-offs

- [漏加 `is_deleted = 0`] → 已删行会漏回前台。查询集中走 D2 的条件，并为登录、任务领取、素材内容各留一条验收。
- [仍有代码 `db.delete` 父行] → 改成 `RESTRICT` 后会直接失败。实现时把前台删除改成更新标记，并搜掉剩余的 `db.delete`。
- [后台硬删版本或项目] → 超管可以做到，前台版本仍不提供删除。硬删前 409 会挡住仍有引用的行。
- [迁移面大] → 先加列（默认 0，旧数据都算未删除），再改索引和外键，最后改读写。回滚时列可留着；若已有 `is_deleted = 1` 的行，旧代码会把它们又显示出来，所以回滚前需要先恢复或硬删这些行。

## Migration Plan

1. Alembic：全部业务表加三列；表注释与列注释；部分唯一索引加上 `is_deleted = 0`；`CASCADE` 改为 `RESTRICT`。
2. 发布带过滤与软删除的 API，以及超管后台。
3. 配置至少一个 `PLATFORM_ADMINS` 用户后再使用后台。

## Open Questions

无。前台不提供恢复；恢复只在后台。

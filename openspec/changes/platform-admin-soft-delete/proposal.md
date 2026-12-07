# Proposal

## Why

现在的删除是物理删除，外键级联会把子行一起抹掉，删错无法恢复。日常删除应改成可恢复的软删除；物理删除只放在平台超管后台。

## What Changes

- **BREAKING**：`backend/app/models/` 里的每一张表都增加 `is_deleted`（`0` 未删除，`1` 已删除），并记录删除时间与删除人。前台与普通业务接口只返回 `is_deleted = 0` 的行。
- **BREAKING**：前台已有的删除只把对应行的 `is_deleted` 置为 `1`，不执行 `DELETE`，不删 BlobStore 对象，也不删服务器入库源文件。原来会拒绝的删除（素材仍被数据集或已发版本引用、类别仍被使用、素材库子树中有不能删的素材）仍然拒绝，且不改标记。
- 软删除可恢复。恢复把 `is_deleted` 置回 `0`。项目页面不提供恢复，也不提供物理删除。
- 平台超管（`is_platform_admin`，不是项目角色）有单独后台：可对任意表的行软删除、恢复，或物理删除。项目负责人不能物理删除。
- 物理删除由代码按该行处理；仍有其他行引用时拒绝。不使用 `ON DELETE CASCADE` 清子行。纳入本规则的现有级联外键改为 `RESTRICT`。可选关联上的 `ON DELETE SET NULL` 保留。

## Capabilities

### New Capabilities

- `soft-delete`：全表 `is_deleted`、前台只读未删除行、前台删除只软删、可恢复
- `platform-admin`：平台超管、后台软删 / 恢复 / 硬删，项目角色不能硬删

### Modified Capabilities

- （无）主规格尚未归档。本 change 取代 `bootstrap-labeltrace-platform` 与 `model-train-infer` 里「删除即硬删」的场景；实现时同步改写那些场景。

## Impact

- 后端：全部业务表加列与注释；Alembic；列表/详情/任务领取统一过滤 `is_deleted = 0`；现有 DELETE 改为软删除；超管 API
- 前端：删除后对象从项目页消失；新增仅超管可见的后台（沿用产品 light/dark）
- 配置：`PLATFORM_ADMINS` 启动时把列出的用户名标为超管（只提升，不自动降权）
- 标注台里删掉一个框仍是改标注内容，不是软删 `annotations` 行

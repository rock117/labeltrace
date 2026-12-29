# Design

## Context

See proposal.md — Why。现状：项目词表 `tags` 只被 `asset_tags` 挂到素材；`DELETE /projects/{id}/tags/{tagId}` 已在同一事务软删素材挂载再软删词表，但标签页只展示 `asset_count`，删除确认不按实体分列。数据集列表 `GET /projects/{id}/datasets` 无标签字段与筛选；详情 URL 为 `?dataset=`。后台通用恢复只还原目标行，不会自动还原关联表。

约束：外键 RESTRICT、软删除、禁止推测归属、列表筛某一类只查该类挂载、URL 可分享、关键写操作记审计。

## Goals / Non-Goals

**Goals:**

- 项目内一份词表，数据集与素材共用 `tagIds`。
- 删标签可解绑并删除；恢复词表不恢复旧挂载。
- 标签页用量按实体分列；数据集列表/详情可挂、可筛、可分享。

**Non-Goals:**

- 不建模型挂载表，不加 `PUT /models/{id}/tags`。
- 不做 `tagMatch=all`；多标签筛选保持并集。
- 不把删标签收成仅负责人。
- 不借本变更把项目数据集列表改成分页（维持现网一次返回；筛选在服务端完成后返回匹配行）。

## Decisions

### D1. 挂载表按实体拆，词表不拆

新增 `dataset_tags`，形态对齐 `asset_tags`：复合主键 `(dataset_id, tag_id)`、`tag_id` 索引、软删除列、外键 `dataset_id → datasets.id` 与 `tag_id → tags.id` 均为 `ON DELETE RESTRICT`。唯一约束与主键同列。

**为何不**在 `tags` 上加实体类型，或做一张多态挂载表：筛某一类列表必须只查该类挂载；分表后查询条件就是该表，避免「共享挂载被当成另一类归属」。以后若做项目模型标签，再加 `ml_model_tags`，仍引用同一 `tags.id`。平台目录模型若要标签，另开平台域词表，不进本项目 `tags`。

`tags` / `datasets` 表注释同步：词表用途改为共用；`tags` 被 `asset_tags` 与 `dataset_tags` 引用。实现时更新模型注释、Alembic `COMMENT ON`、bootstrap design D4 文件索引。

备选：JSONB 数组存在 `datasets.tag_ids`。否决：难做用量统计、难软删解绑、和现有 `asset_tags` 不一致。

### D2. 覆盖写入复用素材挂载算法

`PUT /datasets/{id}/tags` 与现有 `PUT /assets/{id}/tags` 同一语义：校验全部 `tagIds` 属于该对象所在项目且未删除；对该对象已有挂载（含已软删行）做差量——不在集合中的未删行软删；集合中缺失则插入；曾软删则 `restore_deleted`。GET 返回该对象当前未删除标签。

权限：写操作为 `WRITE_ROLES`；读为项目成员。跨项目或已软删 tag id → 4xx，目标集合不变。

抽取共用「按 tagIds 覆盖挂载」逻辑，避免两套恢复/软删分叉。请求体继续用现有 `tag_ids` 字段（与素材 PUT 一致）。

### D3. 删除：显式解绑，不靠级联

删除标签仍要求写权限。同一事务：

1. 查出并 `mark_deleted` 该 `tag_id` 在 `asset_tags`、`dataset_tags` 中所有未删除行（含挂在已软删数据集/非库可见素材上的行，避免留下指向已删词表的活挂载）。
2. `mark_deleted` 词表项。
3. `commit` 成功后 `record_audit`（`action` 如 `tag.delete`，summary 含项目与标签名）。审计失败只打 logger，不回滚业务。

创建/改名目前也未入库审计；本变更一并补上，与「创建/删/改名」审计规则对齐。

用量给 UI：`dataset_count` = 未删除 `dataset_tags` join 未删除 `datasets`；`asset_count` 维持现网（未删除挂载且素材 `library_visible`）。删除解绑范围大于用量口径：解绑清全部未删挂载行，弹层展示的是列表上能对上的用量。

备选：有挂载则 409。已拍板否决。备选：数据库 ON DELETE CASCADE。否决：与全库 RESTRICT + 软删除不一致。

### D4. 恢复词表不恢复挂载

后台 `POST /admin/rows/restore` 恢复 `tags` 行时，不扫描、不 `restore_deleted` 挂载行。同名未删冲突仍拒绝。前台无标签恢复入口。

### D5. 数据集列表筛选与 URL

`GET /projects/{projectId}/datasets` 增加可重复 query `tag_ids`；多值并集，只查 `dataset_tags`。列表与详情 `DatasetOut` 增加 `tags: [{id, name}]`。非法/他项 tag id：忽略或 4xx 均可，但 MUST NOT 因素材挂载命中数据集；实现取 4xx，避免静默空结果被当成「没筛到」。

产品 URL：列表用可重复 `tag` query（与素材搜索页一致）。`?dataset=` 仍是详情真相。打开详情时 MUST 保留已有 `tag` query，禁止 `setParams({ dataset })` 清掉筛选。返回列表去掉 `dataset`，保留 `tag`。仅有 `dataset` 的深链行为不变。

列表筛选条用 `lt-list-toolbar` / `lt-list-toolbar-field`。无数据集与筛空两种空态分开。有写权限时在详情提供覆盖式打标签；只读只显示芯片。

### D6. 管理页与删除交互

标签表列：名称、数据集数、素材数、创建人、创建时间。删除：两列用量均为 0 时确认「删除」；否则弹层写「数据集 N · 素材 M」，主按钮「解绑并删除」。本变更无模型列。进行中状态只绑在该行删除按钮（`useActionPending`）。

## Risks / Trade-offs

- [打开详情冲掉 `tag` query] → 改 `openDataset` / `leaveDataset` / 非法 dataset 回列表时保留 `tag`。
- [用量与解绑范围不一致：非库可见素材挂载不计入 `asset_count` 但仍会被解绑] → 弹层用列表口径；服务端解绑全部未删挂载，避免活挂载指向已删词表。
- [数据集列表仍一次返回] → 本变更不改分页；筛选在服务端做，避免前端用已加载行当全量真相。
- [`openDataset` 与深链 effect 依赖 URL] → 筛选以 URL 为准，不写 localStorage。

## Migration Plan

1. Alembic 建 `dataset_tags`（revises 当前 head `20261215_0063`），写表/列注释；更新 `tags`、`datasets` 表注释。
2. 部署后旧数据集无挂载，列表 `tags` 为空数组；无需回填。
3. 回滚：停用新 API/UI 后可 drop `dataset_tags`；已软删的素材挂载与词表保持软删语义，不自动恢复。

## Open Questions

以下不挡本变更实现，维持 proposal 后定：

- 删标签是否改为仅负责人。
- 列表是否增加 `tagMatch=all`。
- 模型标签先做项目 `ml_models`，还是平台目录也要（平台域另表）。

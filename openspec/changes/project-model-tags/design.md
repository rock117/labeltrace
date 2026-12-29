# Design

## Context

See proposal.md — Why。现状：项目词表 `tags` 已挂到 `asset_tags` 与 `dataset_tags`；标签列表返回 `dataset_count` 与 `asset_count`；删除标签会解绑这两张挂载表。项目模型 `ml_models` 列表分页返回，无标签字段与筛选。平台目录 `assist_models` 与项目模型分离。模型导入/删除仅负责人。

约束：外键 RESTRICT、软删除、禁止推测归属、筛某一类只查该类挂载、URL 可分享、关键写操作记审计、一文件一表。

## Goals / Non-Goals

**Goals:**

- 项目模型挂同一套 `tags.id`；训练/导入不自动打标。
- 模型列表服务端按标签并集筛选后再分页，筛选进 URL。
- 标签页分列模型用量；删除标签同时解绑模型挂载。

**Non-Goals:**

- 不给 `assist_models`、训练 Run、推测 Run、数据集版本挂项目标签。
- 不做 `tagMatch=all`；多标签筛选保持并集。
- 不把模型标签写权限扩到标注员（模型导入/删除仍仅负责人）。
- 不在推测新建页按标签筛模型。

## Decisions

### D1. 再加一张挂载表，词表不拆

新增 `ml_model_tags`，形态对齐 `dataset_tags`：复合主键 `(model_id, tag_id)`、`tag_id` 索引、软删除列、外键 `model_id → ml_models.id` 与 `tag_id → tags.id` 均为 `ON DELETE RESTRICT`。唯一约束与主键同列。

**为何不**复用多态挂载或 JSONB：筛模型必须只查模型挂载；与现有两张挂载表一致，便于用量统计和软删解绑。平台目录若要标签，另开平台域词表。

`tags` / `ml_models` 表注释同步；bootstrap design D4 补 `ml_model_tag.py` → `ml_model_tags`。后台 `_LABELS` 增加该表。

### D2. 覆盖写入复用现有差量算法

`PUT /models/{id}/tags` 与 `PUT /datasets/{id}/tags` 同一语义：校验全部 `tag_ids` 属于该模型所在项目且未删除；对已有挂载（含已软删行）做差量。GET 返回当前未删除标签。`replace_tags` 扩展接受 `MlModel`。

权限：读为项目成员；写为 `OWNER_ROLES`。跨项目、已软删或不存在的模型/标签 → 4xx，目标集合不变。成功后 `record_audit`（`model.tags.update`）。

### D3. 列表筛选在分页前完成

`GET /projects/{projectId}/models` 增加可重复 `tag_ids`；多值并集，只查未删除 `ml_model_tags`。`total` 为筛选后的数量。非法 tag id → 4xx。列表与详情 `ModelOut` 增加 `tags: [{id, name}]`。

产品 URL：`/p/:projectId/models` 用可重复 `tag` query。筛选条用 `lt-list-toolbar`。无模型与筛空两种空态分开。改筛选重置第 0 页。负责人在列表行提供覆盖编辑；非负责人只显示芯片。行内操作继续用 `lt-table-actions`。

### D4. 用量、删除与恢复

`model_count` = 未删除 `ml_model_tags` join 未删除 `ml_models`。删除标签同一事务再软删该 `tag_id` 在 `ml_model_tags` 的全部未删除行（含已软删模型上的行），再软删词表。弹层用量含「模型 K」。恢复 `tags` 行不扫描、不恢复模型挂载。

### D5. 不从血缘推断标签

训练成功登记模型、导入权重，挂载表不插入行。禁止用 `version_id` / 数据集标签给新模型打标。

## Risks / Trade-offs

- [模型列表当前未把筛选写入请求] → 列表请求带与 URL 一致的 `tag_ids`/`limit`/`offset`，禁止前端用当前页当全量。
- [用量与解绑范围不一致：已删模型挂载不计入 `model_count` 但仍会被解绑] → 弹层用列表口径；服务端解绑全部未删挂载。
- [标注员能给数据集打标、不能给模型打标] → 与模型管理权限对齐；只读仍可见芯片和筛选。

## Migration Plan

1. Alembic 建 `ml_model_tags`（revises 当前 head `20261226_0065`），写表/列注释；更新 `tags`、`ml_models` 表注释。
2. 部署后旧模型无挂载，列表 `tags` 为空数组；无需回填。
3. 回滚：停用新 API/UI 后可 drop `ml_model_tags`；已软删挂载与词表保持软删语义。

## Open Questions

无。词表删除权限仍沿用现网「有写权限」。

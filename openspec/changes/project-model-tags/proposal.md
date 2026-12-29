# Proposal

## Why

项目标签已作为给人检索用的共用词表，挂在素材和数据集上。训练产物与导入权重目前不能用同一套词归类和筛选，模型一多只能靠名称翻页查找。同名词义相同，且筛选只应看模型自己的挂载，因此项目模型应接入同一词表，而不是另建一套模型标签。

## What Changes

- 项目扁平词表 `tags` 继续全项目共用：同一名字可挂到素材、数据集与项目模型（`ml_models`，含 `import` 与 `training`）。
- 新增模型挂载表 `ml_model_tags`；`GET/PUT /models/{id}/tags` 覆盖写入，语义与数据集/素材相同。
- 模型列表与详情返回当前未删除标签；`GET /projects/{id}/models` 支持重复 `tag_ids` 并集，只查 `ml_model_tags`，且先筛选再分页。
- 训练成功或导入登记的新模型标签为空；MUST NOT 从训练所用数据集或版本自动继承标签。
- 标签列表与标签页增加未删除模型数 `model_count`；删除标签时同一事务解绑 `ml_model_tags`。有挂载时确认层展示「数据集 N · 素材 M · 模型 K」。
- 产品 UI：模型列表展示芯片、按标签筛选（可重复 `tag` query）、负责人可覆盖编辑；非负责人只读。标签页增加模型数列。
- 平台自动标注目录 `assist_models`、训练 Run、推测 Run、数据集版本不挂项目标签。

本变更**不做**：`tagMatch=all`、推测页按模型标签选模型、把标签同步到平台目录、训练成功自动打标。

## Capabilities

### New Capabilities

- （无）模型挂载写入既有 `project-models`；词表用量与共用规则写入既有 `asset-tags`。

### Modified Capabilities

- `asset-tags`：词表可挂项目模型；列表与标签页增加 `model_count`；删除解绑覆盖模型挂载；恢复词表仍不恢复挂载。
- `project-models`：模型可挂/摘同一套项目标签；列表与详情展示芯片；列表可按标签并集筛选且分页。

## Impact

- 表：新增 `ml_model_tags`（一文件一表 + 迁移与注释）；`tags`、`ml_models` 表注释改为共用词表引用。
- API：`GET/PUT /models/{id}/tags`；模型列表/详情带 `tags`，列表支持 `tag_ids`；标签列表增加 `model_count`；删除标签事务覆盖 `ml_model_tags`。
- UI：`ModelsPage` 芯片、筛选与负责人编辑；`TagsPage` 模型数列与删除用量。
- 审计：覆盖写入模型标签记审计。
- 文档：`docs/guides/概念与关系.md`、数据集从上传到发版中的标签说明。
- 后台：`_LABELS` 增加 `ml_model_tags`；恢复 `tags` 行不恢复模型挂载。

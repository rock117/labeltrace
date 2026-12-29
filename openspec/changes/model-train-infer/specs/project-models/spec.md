## ADDED Requirements

### Requirement: 项目模型注册表
系统 SHALL 在项目下维护模型列表，每条模型含：名称、来源（`import` | `training`）、状态（至少 `ready`）、权重格式/`format`（文件扩展名，如 `pt`/`rknn`/`dxnn`）、可选关联 `version_id` / `training_run_id`、冻结的 `classes`、可选说明 `desc`、当前未删除标签 `tags: [{id,name}]`、创建人与时间。产品 UI 展示名称 MUST 带扩展名（名称本身无后缀时从权重文件名或 `format` 补上）。列表 API MUST 分页（`limit`/`offset`/`total`）。产品 UI SHALL 提供侧栏「模型」入口与分页列表，并展示各模型标签芯片。

#### Scenario: 打开模型列表
- **WHEN** 用户打开项目模型页
- **THEN** 看到本项目已登记模型（含导入与训练产物），并显示带来源扩展名的名称、来源、标签芯片与时间

### Requirement: 外部导入模型
项目负责人 SHALL 能上传权重文件登记为 `source=import` 的模型（可选名称、备注、说明 `desc`、classes）。文件 MUST 经 BlobStore 存储；导入成功后状态为 `ready`。非负责人 MUST 被拒绝。

#### Scenario: 导入权重
- **WHEN** 负责人上传合法权重并提交
- **THEN** 模型出现在列表且可下载该文件

### Requirement: 训练产物登记
当训练 Run 成功且产生权重产物时，系统 SHALL 自动创建 `source=training` 的模型，关联该 `training_run_id` 与训练所用 `version_id`，并复制 metrics/classes 快照。

#### Scenario: 训练成功可见模型
- **WHEN** 某 training run 变为 succeeded 且含 weights 产物
- **THEN** 模型列表新增对应条目，详情可追溯到该 Run 与版本

### Requirement: 模型下载与删除
成员（含 viewer）SHALL 能下载 `ready` 模型的权重文件。仅负责人可软删除模型（前台不再列出；权重文件保留，直至平台超管物理删除）。删除须可追溯日志。

#### Scenario: 下载
- **WHEN** 用户请求下载某 ready 模型的主权重
- **THEN** 返回文件内容或等价下载响应

### Requirement: 项目模型挂载标签
系统 SHALL 允许给未删除的项目模型挂多个本项目未删除标签、摘除标签，且不得改写权重、来源、训练关联或类别快照。覆盖式写入 MUST 使用与素材、数据集相同的项目词表 `tag_ids`。仅项目负责人 MUST 能在产品 UI 覆盖式编辑该模型标签；标注员与只读成员 MUST 能看到芯片但 MUST NOT 看到写入口。新导入或训练登记的模型 MUST 以空标签集合出现，MUST NOT 从训练所用数据集或版本复制标签。

#### Scenario: 给模型挂标签
- **WHEN** 负责人给模型 M 挂上 `夜班` 与 `产线A`
- **THEN** 模型列表与详情均显示这两个标签芯片

#### Scenario: 覆盖写入替换模型标签
- **WHEN** 模型 M 已挂 `夜班`，负责人覆盖提交仅含 `产线A` 的标签集合
- **THEN** M 不再显示 `夜班`，只显示 `产线A`

#### Scenario: 非负责人不能改模型标签
- **WHEN** 标注员或只读成员打开模型列表
- **THEN** 可见已挂标签，界面不提供编辑标签入口

#### Scenario: 训练产物不继承数据集标签
- **WHEN** 数据集 A 已挂 `夜班`，其版本训练成功并登记模型 M
- **THEN** M 的标签为空，需负责人另行挂载后才显示 `夜班`

### Requirement: 按标签筛选模型列表
系统 SHALL 支持按一个或多个标签筛选项目模型列表；多标签取并集（命中任一即可），且 MUST 只查询模型挂载，MUST NOT 因训练来源数据集或素材挂了同一标签而命中未挂该标签的模型。筛选 MUST 在分页之前由服务端完成。筛选条件 MUST 可反映在可分享 URL（`/p/:projectId/models` 的可重复 `tag` query）；打开带该 query 的地址 MUST 按 URL 筛选。非法、跨项目或已删 `tag_ids` MUST 返回 4xx。无匹配时 MUST 给出与「项目尚无模型」可区分的空态。改筛选 MUST 回到第 0 页。

#### Scenario: 多标签并集筛选模型
- **WHEN** 用户用标签 `夜班` 与 `产线A` 筛选模型列表
- **THEN** 只列出挂有其中任一标签的未删除模型，结果仍分页

#### Scenario: 数据集挂了同名标签不命中模型
- **WHEN** 数据集 A 挂了 `夜班`，模型 M 未挂 `夜班`，用户按 `夜班` 筛模型
- **THEN** 结果不含 M

#### Scenario: 拷贝筛选 URL 复现
- **WHEN** 已登录用户打开带标签筛选 query 的 `/p/:projectId/models?...`
- **THEN** 列表按该标签条件展示，与发出该链接时一致

#### Scenario: 筛空与尚无模型可区分
- **WHEN** 项目有模型但当前标签筛选无匹配
- **THEN** 界面给出「无匹配」类空态，而不是「尚无模型」

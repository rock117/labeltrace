## ADDED Requirements

### Requirement: 项目模型注册表
系统 SHALL 在项目下维护模型列表，每条模型含：名称、来源（`import` | `training`）、状态（至少 `ready`）、权重格式/`format`（文件扩展名，如 `pt`/`rknn`/`dxnn`）、可选关联 `version_id` / `training_run_id`、冻结的 `classes`、可选说明 `desc`、创建人与时间。产品 UI 展示名称 MUST 带扩展名（名称本身无后缀时从权重文件名或 `format` 补上）。列表 API MUST 分页（`limit`/`offset`/`total`）。产品 UI SHALL 提供侧栏「模型」入口与分页列表。

#### Scenario: 打开模型列表
- **WHEN** 用户打开项目模型页
- **THEN** 看到本项目已登记模型（含导入与训练产物），并显示带来源扩展名的名称、来源与时间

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

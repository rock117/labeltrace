# Proposal

## Why

独立后台已从工作区拆出，但超管仍缺面向运维的专用能力：用户只能审核、不能禁用/软删恢复；素材只能走通用「数据行」表操作、无法按条件检索；智能标注模型目录只能填服务器路径，不能上传权重、不能挂接项目训练产物、也缺少描述字段。需要把后台做成可用的运维台。

## What Changes

- **用户管理**：超管列表可按状态筛选（含已软删）；支持软删除、恢复；新增「禁用 / 启用」（禁用账号不可登录，与审核状态、软删分离）；禁止超管对自身软删/禁用。
- **素材管理**：超管跨项目检索素材（文件名、media_kind、主归属库/项目、软删状态等）；对单条执行软删、恢复、硬删（硬删规则与现网 admin rows 一致：引用阻塞则拒绝）。
- **模型管理（智能标注目录）**：扩展 `assist_models`：必填/可填描述；来源含服务器路径、上传权重（经 BlobStore）、官方预设一键下载、从项目 `ml_models` 选用已有权重；后台「模型管理」页替换/升级现「辅助模型」导航；标注台仍只读启用列表。
- 后台导航改为：**用户管理 / 素材管理 / 模型管理**（原「数据行」通用表工具可保留为次要入口或收折，本 change 不删除既有 rows API）。

## Capabilities

### New Capabilities

- `admin-user-ops`: 平台超管对用户的软删/恢复与启用禁用
- `admin-asset-ops`: 平台超管对素材的检索与软删/恢复/硬删
- `admin-assist-model-ops`: 智能标注模型目录的描述、上传与从项目模型引入（在既有目录之上增强）

### Modified Capabilities

- （无主 `openspec/specs/` 归档；行为增量以本 change 下 delta 为准。既有 `assist-model-catalog` / `platform-admin` 约定由本 change 扩展，不另开近义能力名。）

## Impact

- 后端：`users` 增 `is_disabled`；`assist_models` 增 `description` / `source` / 可选 `ml_model_id` 或 `storage_key`；Admin API 扩展；登录拒绝禁用与软删用户
- 前端：`frontend/src/admin/` 三页重构导航与面板
- 存储：权重上传走 BlobStore（或落 `ASSIST_WEIGHTS_DIR` 的受控 key），禁止领域层写死本地路径拼接
- 文档：`docs/guides/` 补超管操作说明

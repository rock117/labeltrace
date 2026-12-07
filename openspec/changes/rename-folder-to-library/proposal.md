# Proposal

## Why

产品里「素材库」页下再套一层「目录 / 根目录」，心智别扭：落地像进了空根，用户却要先建目录才能上传。应把归档节点本身称为**素材库**——项目下可有多个、可嵌套——并去掉「根目录」概念，表 / API / 字段与文案一并改名，避免产品和实现两套说法。

## What Changes

- **BREAKING**：领域实体 `Folder` → `Library`；表 `folders` → `libraries`；`assets.folder_id` → `assets.library_id`；相关索引 / 外键 / 注释同步。
- **BREAKING**：HTTP 路径与载荷由 `/folders`、`folder_id` 改为 `/libraries`、`library_id`（无双路由兼容期）。
- 产品与 spec 用语：「目录 / 子目录 / 根目录」→「素材库 / 子素材库」；项目级列表态不再称为根目录。
- 行为保持：可多层嵌套；同级名称唯一；库可见素材必须挂在某个素材库节点；顶层节点 `parent_id` 为空（实现细节，产品不叫「根」）；上传前须选中具体素材库（禁止静默创建）。
- 客户端工作区（D12）：`library.folder` → 当前选中素材库节点（如 `library.current`），换节点清空其子树；旧 localStorage 形态可读迁移后丢弃。
- 文档 `docs/guides/` 与 design D4 文件索引同步。

## Capabilities

### New Capabilities

（无）

### Modified Capabilities

主规格尚未归档到 `openspec/specs/`；下列路径与现网行为契约所在能力一致（见 `bootstrap-labeltrace-platform/specs/`），本 change 以同名 delta 修订。

- `asset-library`：目录树改为可嵌套素材库树；去掉根目录产品概念；上传 / 列表 / 移动 / 删除挂靠 `library_id`
- `video-ingest`：视频上传与库浏览文案/归属改为素材库节点
- `project-workspace`：资源归属与工作区嵌套中的「目录」改为「素材库」；权限 UI 文案同步
- `server-ingest`：服务器目录镜像生成素材库树（非 Folder）
- `asset-tags`：跨素材库筛选（原「跨目录」）
- `datasets`：加入后仍保留在原素材库等措辞
- `dataset-import`：导入隐藏素材不出现在素材库浏览
- `lineage`：血缘返回素材库路径（若有）而非「目录路径」

## Impact

- **后端**：`models/folder.py` → `library.py`；`api/folders.py` / `services/folders.py` 及引用处；Alembic 迁移；测试 `test_folders.py` 等
- **前端**：`LibraryPage`、`types`、`workspaceStorage`、Datasets/Ingest 相关文案与 API 调用
- **规则 / OpenSpec**：`.cursor/rules/ownership-nested-structure.mdc` 与 bootstrap design D12 示例形态需与本 change 对齐（实现时改规则与本 change design）
- **不改**：`library_visible` 语义与字段名（仍表示是否出现在素材库浏览）；BlobStore / Job 抽象；数据集与标注主体路径

# Tasks

## 1. 数据模型与迁移

- [x] 1.1 将 `Folder` 模型改为 `Library`（`libraries` 表、注释、部分唯一索引 `uq_library_*`），`assets.folder_id` → `library_id`；更新 D4 文件索引与 `models/__init__.py`；核对模型注释与约束一致
- [x] 1.2 新增 Alembic 迁移：rename 表/列/索引/COMMENT；本地 `alembic upgrade head` 后现有树数据与素材归属可查

## 2. 后端 API 与领域服务

- [x] 2.1 将 `api/folders.py` / `services/folders.py` 改为 libraries 路由与服务；`main.py` 挂载；路径与载荷按 design D2；全仓后端无残留 `/folders`、`Folder`、`folder_id`（`library_visible` 除外）
- [x] 2.2 更新 assets / ingest / tags / lineage 等引用与响应字段（含移动、血缘路径）；相关单测/集成测随改
- [x] 2.3 将 `test_folders.py` 改为 libraries 场景（顶层创建、嵌套、重名 409、上传、删除子树）；`pytest` 相关用例通过

## 3. 前端与工作区

- [x] 3.1 更新 `types` 与全部 API 调用为 `/libraries`、`library_id`；`LibraryPage` 文案去掉「目录/根目录」，落地为顶层素材库列表；嵌套/上传/删除回父或全部可用
- [x] 3.2 修订 `workspaceStorage`：`library.current` 替代 `library.folder`；读旧键迁移；换库清空 video 子树；同步 `.cursor/rules/ownership-nested-structure.mdc` 示例
- [x] 3.3 扫 Datasets / ServerIngest / 其它 UI 中「目录」产品文案与类型引用，手工点开素材库页确认无「根目录」且上传须先选库

## 4. 文档与契约对齐

- [x] 4.1 更新 `docs/guides/概念与关系.md`、`数据集从上传到发版.md` 等：Folder/目录 → 素材库；无根目录表述
- [x] 4.2 在 bootstrap `design.md` D2/D4/D12 与 API 表中将 Folder 示例改为 Library（或加注「已被 rename-folder-to-library 取代」），避免双源真相；本 change design 保持为准

## 5. 集成验收

- [x] 5.1 手工走通：创建顶层库 → 嵌套子库 → 上传视频/图 → 抽帧审查 → 删除空子库回到父；界面与 API 均无 folder/根目录
- [x] 5.2 全仓检索 `folder`/`/folders`/`根目录`（排除历史迁移文件名与无关词如 BLOB 根）；遗漏清零或注明例外

## Workflow follow-up

- 实现完成并验收后，按项目流程 archive 本 change（或先 sync specs，若主规格仍空则随 archive 写入 `openspec/specs/`）。
- bootstrap-labeltrace-platform 仍为历史主 change；本 change 为其后的命名修订，归档时注意勿覆盖未合并的语义。

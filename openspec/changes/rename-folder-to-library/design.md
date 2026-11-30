# Design

## Context

见 `proposal.md` Why。现状：`folders` 表 + `/folders` API + UI「目录/根目录」；库可见素材 `folder_id`；工作区 `library.folder`（D12）。行为（嵌套、同级唯一、上传须选节点、删除含子树）已在 bootstrap 落地；本 change 做**命名与心智对齐的破坏性重命名**，不改变树形行为。

约束：一表一文件与注释/迁移同步；禁止静默创建域对象；按归属嵌套；无双路由兼容期（P0 内网产品，前端同发）。

## Goals / Non-Goals

**Goals:**

- 领域 / 表 / API / 前端 / 文档统一为 Library（素材库）
- 产品去掉「根目录」文案与心智；顶层 = 无父的素材库列表
- 迁移保留既有树数据与 `assets` 归属
- 更新 D12 工作区形态与 cursor rule 示例

**Non-Goals:**

- 不砍嵌套、不改 `library_visible` 字段名/语义
- 不引入第二套 Folder 兼容 API
- 不改 BlobStore / Job / 标注 / 发版主体逻辑（仅随标识符重命名触及处）

## Decisions

### D1. 实体与表重命名

| 旧 | 新 |
|----|----|
| `Folder` / `folders` | `Library` / `libraries` |
| `assets.folder_id` | `assets.library_id` |
| 部分唯一索引 `uq_folder_*` | `uq_library_*`（语义不变：`parent_id IS NULL` 顶层；非空为同级子库） |

- 模块：`backend/app/models/library.py`（删 `folder.py`）；D4 索引同步。
- **保留** `library_visible`：表示是否出现在素材库浏览；与 FK `library_id` 并存，不改名以免混淆「是否可见」与「挂在哪个库」。

备选：仅改 UI 文案 → 已否决（产品/实现两套词）。

### D2. API 路径与载荷（BREAKING）

| 旧 | 新 |
|----|----|
| `GET/POST /projects/{id}/folders` | `.../libraries` |
| `GET/PATCH/DELETE /folders/{id}` | `.../libraries/{id}` |
| `GET/POST /folders/{id}/assets` | `.../libraries/{id}/assets` |
| body/query `folder_id` / `parent_id`（父目录） | `library_id` / `parent_id`（父素材库，语义同） |
| 响应字段 `folderId` 等 | `libraryId` |

移动素材：`target_folder_id` → `target_library_id`。血缘里目录路径字段改为素材库路径（如 `library_path`）。

无旧路径别名；前后端同版本发布。

### D3. 「无根目录」仅产品层

- DB：顶层仍 `parent_id IS NULL`（实现需要，非用户概念）。
- UI：面包屑首页为「全部」或省略；占位「新建素材库 / 在此下新建子素材库」；空态不出现「根目录」。
- 未选中库：只列顶层库 + 创建入口；上传禁用（与现「须先选目录」同约束）。

### D4. 工作区嵌套（修订 D12）

```text
labeltrace.project = {
  id, name,
  library: {
    browseKind,
    current: { id, name, video: { id, name, extractJobId } | null } | null
  },
  dataset: { id, name, assetId, versionId } | null
}
```

- `library.current` = 当前选中的素材库节点；换 id 清空 `video` 子树。
- 读旧 `library.folder` / 扁平 `folderId`：迁移写入 `current` 后不再写回旧键。
- 同步 `.cursor/rules/ownership-nested-structure.mdc` 与 bootstrap design D12 示例（实现任务内改）。

### D5. 迁移策略

单次 Alembic：

1. rename table `folders` → `libraries`
2. rename FK column `assets.folder_id` → `library_id`（及约束名）
3. rename indexes；`COMMENT ON` 与模型注释对齐
4. 数据行不改（id / parent_id / path 保留）

回滚：反向 rename（仅未依赖新 API 的窗口内）。

### D6. 代码与测试触点（观察所得）

- 后端：`api/folders.py`、`services/folders.py`、`models/folder.py`、`assets`/`ingest`/`tags`/`lineage` 等引用；`main.py` router；`tests/test_folders.py`
- 前端：`LibraryPage.tsx`、`types.ts`、`workspaceStorage.ts`、Datasets/Ingest 文案与调用
- 文档：`docs/guides/概念与关系.md`、`数据集从上传到发版.md` 等含「目录/根目录」处

## Risks / Trade-offs

- **[Risk] 漏改字符串导致 404** → 全仓 `folder`/`/folders` 检索 + 既有 folder 测试改名后绿
- **[Risk] `library_id` 与 `library_visible` 混淆** → 注释与 API 描述写清；OpenAPI field description
- **[Risk] 工作区旧键残留** → 读时迁移、写时只写新形态
- **[Trade-off] 无 API 兼容期** → 实现简单；要求前后端同发

## Migration Plan

1. 合入迁移 + 后端改名 + 测试
2. 前端与 workspace 同 PR 或紧随发布
3. 更新 guides 与 cursor rule
4. 手工：打开素材库页 → 顶层列表无「根目录」→ 建库/嵌套/上传/删除回到父或全部

## Open Questions

（无；命名与嵌套范围已在探索中确认。）

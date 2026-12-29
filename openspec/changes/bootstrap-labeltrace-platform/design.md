# Design

## Context

- 新仓库，无存量实现。需求与行为契约见同 change 下各 `specs/*/spec.md`；动机见 `proposal.md`。
- **业务现实：甲方素材以拍摄视频为主、基本无现成图片** → 主路径为视频入库 + 抽帧；标注/版本/YOLO 导出仍面向 **frame（图）**。
- 已拍板：目录素材库、扁平标签、多数据集共享引用、标注按数据集隔离、不可变版本、可导入 YOLO 图片包、导入隐藏、引用禁删（软删除）、可插拔 BlobStore、标注类型可扩展。
- **技术栈已锁定：FastAPI + PostgreSQL + React**；标注画布 **Konva + react-konva**；抽帧依赖 **ffmpeg**（或等价）。
- 使用者操作说明：`docs/guides/数据集从上传到发版.md`。

## Goals / Non-Goals

**Goals:**

- 给出分层架构、领域实体与持久化（元数据 vs 可插拔二进制存储）。
- 给出 P0 HTTP 接口契约（含导入与删除保护）。
- 明确「无采集源」数据集与素材库可见性如何共存。
- 明确 BlobStore 抽象与至少两种后端实现的配置方式。
- 按已锁定栈指导实现拆分（FastAPI / PG / React）。

**Non-Goals:**

- 不定稿具体 ORM 细枝末节；**UI 须达产品级**（见 D10），组件库可作底座但禁止默认「未换肤后台模板」交差。
- 不做标签分组、组织树、SSO、在线训练的详细设计。
- P0 不做「将导入素材提升进素材库目录」的完整产品流（可预留字段）。
- P0 不要求同一项目内任意混合多后端热迁移工具（可记录 `storage_backend` 以便日后迁移）。

## Decisions

### D1. 总体架构与技术栈

**已锁定技术栈：**

| 层 | 选型 |
|----|------|
| API | **FastAPI**（Python） |
| 元数据 | **PostgreSQL** |
| 前端 | **React + TypeScript + Vite** |
| 标注画布 | **Konva + react-konva** |
| 标注台状态 | **Zustand**（当前图、boxes、选中、撤销等） |
| 二进制 | BlobStore：`local` / `s3`（与栈独立） |

配套建议：API 侧常用 SQLAlchemy/Alembic 或等价迁移；前端 UI 底座可选用 Radix / 轻量头less + **自有设计令牌**（见 D10），标注画布仍为 Konva。

**产品必做标注类型（实现分期，架构一次预留）：**

| 优先级 | 类型 | `shapes[].type` | 说明 |
|--------|------|-----------------|------|
| **已交付** | 检测框 | `rect` | YOLO detect；导入/导出 detect 包 |
| **已交付** | 分割多边形 | `polygon` | 实例轮廓；导入/导出 segment 包 |
| **已交付** | 笔刷 mask | `mask` | strokes 进 JSON；位图 Blob 另阶段 |
| **已交付** | 关键点 | `keypoint` | 点集（依次落点 → Enter 提交一组）；导入/导出 pose 包；骨架元数据另阶段 |
| **已交付** | 旋转框 OBB | `obb` | 带角度（度）；导入/导出 obb 包 |
| **已交付** | 整图分类 | `classification` | `items` 内 `type=classification` + `classId`；导出/导入 classify |

不在当前产品必做：polyline、椭圆、3D、视频 track、框属性、mask 位图 Blob 等（日后另开需求）。

**标注台画布能力：** 多工具栏（仅启用∩已实现）、快捷键切工具、矩形/多边形/笔刷/关键点/OBB、分类点选、拖拽/变换、类别数字键、上一张/下一张、Ctrl+滚轮缩放与空格/中键平移、本图撤销/重做、几何复制粘贴（可跨图）；多边形/关键点选中后可拖顶点与删点、笔刷含粗细与橡皮、侧栏与画布选中联动改类/删除；坐标与 API `shapes` 对齐。快捷键可在标注台面板查看与重绑（本机 `labeltrace.annotateShortcuts`）。**AI 辅助**（智能点选 / 本图自动标注 / 批量自动标注）见 change `ai-assist-annotate`：真实 ONNX，自动标注层须显式采纳。

#### D1.1 标注类型扩展架构（领域一次建模）

目标：领域/API/存储/前端注册表按多类型设计；加类型以「注册新 Handler」为主，避免改核心表结构。当前已注册并实现上表「已交付」类型。

```text
                    ┌─ AnnotationTypeRegistry（后端）
Dataset.enabled_types ──┤     type → schema 校验 / 导入 / 导出
                    └─ AnnotationToolRegistry（前端）
                          type → Konva 工具 / 渲染器

Annotation.shapes = { format, items: [ { type, cls?, ...typeSpecific } ] }
DatasetVersion.manifest 原样冻结 shapes（含 type）
```

| 扩展点 | 约定 |
|--------|------|
| **类型判别** | 每条 shape 必有 `type`；整图分类可用 `type=classification` 或文档级 `classification` 字段（二选一，实现时固定并写进 API） |
| **数据集启用集** | `Dataset.enabled_annotation_types: string[]`，P0 默认 `["rect"]`；保存标注时只允许启用集内类型 |
| **校验** | 按 type 分派 validator（已注册 rect/polygon/mask/keypoint/obb/classification）；未知/未启用 → 422 |
| **导入/导出** | 按**任务类型**选 codec：导出/导入 `detect`/`segment`/`obb`/`pose`/`classify`；不改 Asset/Version 主流程 |
| **版本快照** | 不解析业务语义，整份 JSON 冻结；旧版含新 type 的数据仍可只读导出（若 codec 已注册） |
| **前端工具** | 工具栏只渲染 `enabled_annotation_types ∩ 已实现工具`；未实现类型不展示，避免半成品入口 |
| **mask 二进制** | 若 mask 过大不宜进 JSONB，用 `storage_backend`+`storage_key` 挂附件，shape 内只存引用——表结构预留，P0 不实现 |

**禁止：** 为每种标注类型复制一套 `AnnotationXxx` 表或按类型拆数据集主键；禁止用无 type 的裸 bbox 数组作为长期契约（P0 起即带 `type`）。

```text
React + Vite
  ├── 素材库 / 数据集 / 导入页
  └── 标注台（react-konva + Zustand）
        │ HTTPS JSON
        ▼
FastAPI（鉴权、领域用例）
   ├── PostgreSQL（元数据、标注、版本快照、导入记录）
   └── BlobStore 抽象
         ├── LocalFsBlobStore（本地目录）
         ├── S3BlobStore（S3 / MinIO 等兼容实现）
         └── （可扩展其它后端）
```

- 开发环境二进制默认 `local`，生产可切 `s3`。  
- 选型依据：P0 仅 YOLO detect；Konva 与 Label Studio 等同技术路线，足够支撑框标注，并便于后续多边形/关键点/OBB；mask 与 CVAT 级能力另阶段评估。

### D2. 领域实体（逻辑模型）

| 实体 | 职责 |
|------|------|
| Project | 租户边界 |
| Membership | 角色集合：`owner` / `annotator` / `viewer`（一人一项目一条记录，可多角色；跨项目独立） |
| Library | 项目内可嵌套素材库（面向库可见素材；无产品「根目录」；见 change `rename-folder-to-library`） |
| Asset | 媒体素材；`media_kind`：`image` \| `video` \| `frame`；存储与可见性字段同前；frame 另含 `parent_video_id`、`frame_index` |
| Tag / AssetTag / DatasetTag | 项目共用扁平词表，素材与数据集分别挂载、计数、筛选；删除先解绑，恢复不重挂 |
| Dataset | 数据集；按 `DatasetClassRef` 有序启用项目类别；**`enabled_annotation_types`** |
| ProjectClass | 项目类别词表：稳定 `id` + `name` + 可选 `color` + `created_at` / `created_by`；无顺序、无 YOLO 编号 |
| DatasetClassRef | 数据集对项目类别的有序启用（`idx`）；标注 `classId` 指向 ProjectClass；YOLO 数字 id 仅按该顺序在导出/导入时编解码 |
| DatasetAsset | 引用 + `split` + 可选 `assignee_user_id`（任务分配；薄版无任务包实体） |
| Annotation | `(dataset_id, asset_id)`；`shapes` 为带 `type` 的异构列表 |
| DatasetVersion | 不可变快照（含当时 `enabled_annotation_types` + shapes） |
| DatasetImport | 导入记录；按任务类型绑定 codec（detect/segment/obb/pose） |
| FrameExtractJob | 一次抽帧任务及设置（mode/stride 等）；产出若干 frame |

**不变式：**

1. Library / Asset / Tag / Dataset / DatasetImport 均属同一 Project。  
2. Annotation 的 asset 必须已在 DatasetAsset 中。  
3. DatasetVersion 发布后只读。  
4. `library_visible = true` 的 image/video MUST 至少挂在一个素材库（`library_assets`）；同一 Asset 可挂多个素材库。Blob 按 `content_hash` 只存一份（local / MinIO 相同）。`assets.library_id` 为可选主展示库（兼容），列表以挂载表为准。  
5. `library_visible = false` 的 Asset 不进 `library_assets`（典型：导入图、抽帧 frame），`library_id` 可空。  
6. 存在未删除的 DatasetAsset 或任一未删除 Version manifest 引用时，禁止软删除 Asset；对象文件不删。物理删除仅平台超管。  
7. Annotation 中每条 shape 的 `type` 必须属于该 Dataset 的 `enabled_annotation_types`，且服务端已注册该 type 的校验器。  
8. 可标注并作为 Dataset 成员的 P0 单位为 `image` 或 `frame`；`video` 不直接作为检测框标注对象。  
9. `frame` 必须有 `parent_video_id`；删除策略上删视频前须处理其子帧引用（P0 可禁止删仍有加入数据集/版本引用的视频及其帧）。

### D2.1 视频优先：领域与主路径

```text
甲方视频
  → 上传 Asset(media_kind=video)
  → 抽帧任务（步长 / 时间间隔可配）
  → 候选 frame × N（挂在该 ExtractJob 下）
  → 【人工审查】浏览 / 多选删除大量无用帧（模糊、重复、无目标…）
  → 将保留的 frame 加入 Dataset
  → 标注 → 发版 → 导出 YOLO
```

审查是主路径上的一环：抽帧只是「候选集」，不是自动全部加入数据集。

| 决策 | 选择 | 说明 |
|------|------|------|
| 标注对象 | **frame / image** | 不在整段 video 上画 YOLO 框 |
| 抽帧 | P0 **物化落盘**为 frame Asset | 复用现有标注/版本/导出；占空间换简单 |
| **抽帧设置** | 每次抽帧任务记录策略（见下） | 必有；同一视频可多次不同设置抽帧 |
| 库浏览 | 目录以 **video** 为主入口；frame 挂在视频详情 / 某次抽帧任务下 | 避免海量帧刷屏 |
| **抽帧后审查** | P0 **必做**：在加入数据集前淘汰无用帧 | 见下「候选帧审查」 |
| 加入数据集 | 「某次抽帧任务中**仍保留**的帧 → 批量/勾选加入」 | 默认不要「未审查全量加入数据集」 |
| **数据集体现设置** | 工作区 / 版本汇总抽帧任务及参数 | 见成员来源摘要 |
| 时间轴 UI | **非 P0** | 审查用缩略图网格 + 多选即可 |
| track_id | **非 P0** | 属标注扩展 |

**候选帧审查（P0）：**

| 点 | 约定 |
|----|------|
| 时机 | 抽帧完成 → **审查** → 再加入数据集（可部分先加入数据集，但产品引导先审） |
| **排序** | **按出现时间升序**（`frame_index` 或等价时间戳）；默认且审查页主列表必须如此，便于沿时间线删连续无用段 |
| 展示 | 缩略图旁显示时间位置（如 `frame_index` 或 `mm:ss.ms`） |
| 操作 | 按 ExtractJob 浏览；单删 / 多选删除；支持框选一段时间范围删除（P0 可用多选模拟；范围删可增强） |
| 删除语义 | **软删除未加入数据集且未进任何版本的 frame**（Blob 保留）；已加入数据集则须先移出数据集或走引用保护（409） |
| 统计 | 任务上记录 `extracted_count` / `kept_count` / `discarded_count` |
| 与再次抽帧 | 仍可换参数再开新 ExtractJob |

**抽帧设置（FrameExtractJob）：**

| 字段 | 说明 |
|------|------|
| `mode` | `stride_frames`（每隔 N 帧）或 `interval_ms`（每隔 T 毫秒） |
| `stride` / `interval_ms` | 对应参数 |
| `video_id` | 源视频 |
| `status` / `stats` | 完成帧数等 |
| 可选 | 起止时间范围、最大帧数、分辨率缩放 |

同一视频可先「每 5 帧」抽一版，再「每 1 秒」抽一版 → **两次任务、两套 frame**（`frame_index` 仍对应该视频时间轴位置；用 `extract_job_id` 区分批次）。

**数据集成员可混合来源（P0 即支持）：**

| 成员 media_kind | 典型 origin | 怎么进集 |
|-----------------|-------------|----------|
| `frame` | `extract` | 某次抽帧任务批量加入 |
| `image` | `upload` | 素材库上传后挑选加入 |
| `image` | `import` | YOLO zip 导入带入 |
| `image` / `video` | `ingest` | 服务器目录硬链接入库（源目录只读） |

同一数据集可以同时包含「抽帧 + 上传图 + 导入图 + 硬链接入库图」。

**数据集如何记录 / 展示数据来源：**

1. **逐成员（权威）** — 不另造平行来源表；看 Asset：  
   - `media_kind`、`origin`  
   - frame：`parent_video_id`、`frame_index`、`extract_job_id` → 抽帧设置  
   - upload：`library_id`、`filename` / `source_path`  
   - import：`import_id`  

2. **数据集级摘要（展示用，可聚合）** — `GET /datasets/{id}` 返回例如：

```text
memberSources: [
  { kind: "extract", videoId, videoName, extractJobId, mode, stride, frameCount: 120 },
  { kind: "upload",  imageCount: 30 },           // 可再按目录细分
  { kind: "import",  importId, packageName, imageCount: 50 }
]
```

3. **发版快照** — 写入 `member_sources`（或等价）；逐成员保留 `asset_id` + `content_hash`，frame 时 MUST 带上 `parent_video_id`、`frame_index`（原视频第几帧）、`extract_job_id`，保证可回答「这张训练图对应原片哪一帧」。

**帧号含义：** `frame_index` = 相对**源视频时间轴**的帧序号（从 0 或 1 起在实现期固定并全站统一），不是「本抽帧任务里的第几张候选」。抽帧步长只影响抽哪些帧，不改变入选帧的 `frame_index`。

- 一个集**不限制**只能一种来源。  
- 界面应能看出混合构成，而不仅是抽帧摘要。

**存储 key 示例：**

```text
proj/{pid}/assets/videos/{hash}.mp4
proj/{pid}/assets/frames/{video_id}/job_{extract_job_id}/{frame_index}.jpg
```

### D3. 存储分工与可插拔 BlobStore

| 存什么 | 存哪 |
|--------|------|
| 实体关系、标注、版本快照、导入记录 | PostgreSQL |
| 原图、缩略图、导出 zip | **BlobStore**（实现可变） |

**逻辑 object key（与后端无关）：**

```text
proj/{project_id}/assets/{content_hash}{ext}
proj/{project_id}/thumbs/{asset_id}.jpg
proj/{project_id}/exports/{version_id}.zip
```

**抽象接口（概念）：**

```text
BlobStore
  # 必选
  put(key, bytes|stream, content_type) -> void
  get(key) -> stream
  delete(key) -> void
  exists(key) -> bool
  # 能力探测（禁止领域层 isinstance 具体后端）
  supports_hardlink() -> bool
  hardlink_from(key, source_path) -> void      # 默认 NotImplemented
  same_filesystem(path) -> bool                # 硬链前置
  try_local_path(key) -> Path | None           # 可 FileResponse/Range 则返回路径
  local_file(key) -> context[Path]             # ffmpeg 等；远程则下载临时文件
  # 可选演进：presign_get / presign_put / ranged_get
```

| 后端 ID | 说明 | 典型配置 |
|---------|------|----------|
| `local` | 根目录下按 key 落文件；支持硬链与 `try_local_path` | `BLOB_BACKEND=local`, `BLOB_LOCAL_ROOT=./data` |
| `s3` | S3 API（AWS S3、MinIO、OSS 兼容模式等）；硬链 false，`local_file` 落临时文件 | `BLOB_BACKEND=s3`, endpoint/bucket/ak/sk/region |

- 领域层只依赖 `BlobStore` + DB 中的 `storage_backend` + `storage_key`；见 rule `blobstore-abstraction`。  
- **P0**：进程级默认一个「写入后端」；读时按 Asset 上记录的 `storage_backend` 选择实现（便于日后换后端而不丢旧文件）。  
- 缩略图、导出包与原图走同一套抽象。  
- 版本快照仍**不复制**原图，靠 hash + BlobStore 取文件；引用禁止删除仍成立。  
- 切 MinIO：改配置即可写新对象；硬链接入库仍要求 `supports_hardlink()`；大视频 Range 可后续用预签名补齐。

### D3.1 展示路径 vs 存储定位（中文 / 空格 / 多层）

**原则：用户可见路径 ≠ BlobStore 路径。** 网页上的目录名、文件名可以含中文、空格与任意深度；二进制定位只使用 `storage_backend` + 基于 `content_hash` 的 `storage_key`。

| 用途 | 字段 / 接口 | 约定 |
|------|-------------|------|
| 多层素材库（可中文、空格） | `libraries.name`、`libraries.path`（冗余面包屑） | UTF-8 文本；同级 `name` 唯一；深度由树表达，不拼进 storage_key |
| 展示用文件名 | `assets.filename` | 保留上传/导入时的原始文件名（可含中文、空格） |
| 可选追溯相对路径 | `assets.source_path` | 如导入包内 `train/产线 A/图 1.jpg`，或硬链接入库根下的相对路径；仅血缘/展示，**不当**存储路径 |
| 硬链接源文件绝对路径 | `assets.source_abspath` | 仅服务端硬链接入库写入，值为当时源文件绝对路径；可空。无外键、无索引。**不当** Blob 定位键 |
| 二进制定位 | `storage_backend` + `storage_key` | key 形如 `proj/{id}/assets/{hash}{ext}`，**禁止**把用户路径、中文、空格写入 key |
| 网页读图 / 下载 | `GET /assets/{assetId}/content` | URL 使用 UUID，不拼接用户目录路径 |

**示例：**

```text
用户看到的路径：  缺陷样本 / 产线 A / 夜班采样 / 图 1.jpg
libraries:        name=缺陷样本 → 产线 A → 夜班采样（Unicode，允许空格）
assets.filename:  图 1.jpg
assets.source_path: （可选）缺陷样本/产线 A/夜班采样/图 1.jpg
storage_backend:  local
storage_key:      proj/3f2c…/assets/a1b2c3d4e5….jpg
读图 URL:         /api/v1/assets/550e8400-e29b-41d4-a716-446655440000/content
```

**下载文件名：** 需要「另存为」原始名时，响应使用  
`Content-Disposition`，并对 `filename` 做 RFC 5987（`filename*=UTF-8''…`）编码，避免中文/空格在下载头中损坏。

**禁止：**

- 使用 `/files/缺陷样本/产线 A/图 1.jpg` 这类用户路径作为内容 URL 或 storage_key。  
- 在 `local` 后端把 `BLOB_LOCAL_ROOT` 下的相对路径建成与用户中文目录镜像（除非运维另有备份策略；产品默认不这么做）。

**导入：** 包内相对路径写入 `source_path` / `filename`；像素仍按 hash 入库；P0 默认不按包内中文目录自动生成库可见 Library 树。

### D3.2 服务端硬链接入库（方案 B）

在**不经浏览器上传、不改源目录**的前提下，把已有磁盘素材/YOLO 目录登记进项目：

| 项 | 约定 |
|----|------|
| 触发 | 产品 UI（仅 owner）`POST /projects/{id}/ingests`；无 CLI |
| 执行 | Job `server_ingest`；记录表 `ingest_runs`（关页后再开仍可查） |
| 二进制 | `BlobStore.hardlink_from`（仅 `supports_hardlink()` 的后端，P0=`local`）；`storage_key` 仍为 hash |
| 前置 | 写入后端 `supports_hardlink()`；源路径 ∈ `INGEST_ALLOW_ROOTS`；`same_filesystem(源)` |
| 删除 | `BlobStore.delete` 只去掉 Blob 硬链，源文件不动 |
| 增量 | 同一路径可重跑：hash 命中复用；新文件链接；YOLO 标签覆盖工作区；不改已发版本；不因源文件消失而自动摘除 |

Docker 需把宿主机素材目录挂进 API 容器，页面填写**容器内路径**。

### D4. 表结构：一文件一表

字段、主键、索引、外键以 `backend/app/models/` 为准：**一张表一个模块**。表注释写明用途、主键、索引、表间关系；每个字段有 `comment`。新增或修改表时，同一任务更新该文件注释，并加 Alembic 迁移把 `COMMENT ON` 写入数据库。本文只保留文件索引，不再复制字段清单。

| 模块 | 表 |
|------|----|
| `user.py` | `users` |
| `system_setting.py` | `system_settings` |
| `project.py` | `projects` |
| `membership.py` | `memberships` |
| `library.py` | `libraries` |
| `library_asset.py` | `library_assets` |
| `asset.py` | `assets` |
| `tag.py` | `tags` |
| `asset_tag.py` | `asset_tags` |
| `project_class.py` | `project_classes` |
| `dataset.py` | `datasets` |
| `dataset_tag.py` | `dataset_tags` |
| `dataset_class_ref.py` | `dataset_class_refs` |
| `dataset_asset.py` | `dataset_assets` |
| `annotation.py` | `annotations` |
| `version.py` | `dataset_versions` |
| `dataset_import.py` | `dataset_imports` |
| `frame_extract_job.py` | `frame_extract_jobs` |
| `video_classify_segment.py` | `video_classify_segments` |
| `ingest_run.py` | `ingest_runs` |
| `job.py` | `jobs` |
| `training_run.py` | `training_runs` |
| `ml_model.py` | `ml_models` |
| `ml_model_file.py` | `ml_model_files` |
| `ml_model_tag.py` | `ml_model_tags` |
| `inference_run.py` | `inference_runs` |
| `prediction_item.py` | `prediction_items` |
| `assist_suggestion.py` | `assist_suggestions` |
| `assist_model.py` | `assist_models` |
| `notification.py` | `notifications` |

数据集详情聚合 `memberSources`（抽帧任务 / 上传图统计 / 导入任务）。发版写入快照字段 `member_sources`。逐成员来源仍以 Asset 字段为准。

**Annotation.shapes / Version.manifest：**

```json
{
  "format": "xyxy_abs",
  "items": [
    { "type": "rect", "classId": "<project_class_uuid>", "bbox": [10, 20, 110, 220] }
  ]
}
```

发版时冻结：`classes`（`[{id,name},…]` 有序）、`enabled_annotation_types`、每条成员的 `shapes`。扩展新类型时只增加 item 形态与 Registry 实现，不改 Version 主表。YOLO 导出时按该有序列表将 `classId` 映射为 `0..n-1`。

### D5. 导入流程（YOLO 包）

约定包内至少能解析：`data.yaml`（或等价 names）、按 split 的 images 与 labels（或可推断的平面结构）；`classify` 为 ImageFolder（`split/{className}/` 或 `split/{className}/images/`，`_unlabeled` 无标签）。导入任务类型：`detect` / `segment` / `obb` / `pose` / `classify`。请求可带 `profile`；缺省时可读 `data.yaml` 的 `task:`，再回落 `detect`。

```text
上传 zip + profile
  → 校验结构 / 预解析
  → 创建 DatasetImport(pending)；stats 记 profile
  → 解析 names → 项目词表按名字复用或新建，并按该顺序启用到目标数据集（不删除词表中其它类别）
  → 确保 enabled_annotation_types 含任务类型对应 type
  → 对每张图：hash → 复用或新建 Asset(origin=import, library_visible=false, library_id=null, import_id=...)
  → DatasetAsset + Annotation（按任务类型 codec 将 txt 转内部 shapes）+ split
  → Import succeeded + stats（含 profile）
```

P0 默认：**导入到新建数据集**（实现简单）；导入到已有空数据集可作为同 API 的可选模式。

去重：若复用到已是 `library_visible=true` 的素材，仍只加 DatasetAsset/Annotation，不改其可见性（避免把库内图藏起来）。

### D6. HTTP 接口契约（P0）

约定：Base `/api/v1`；`401/403/404/409/422`；UUID；ISO-8601 UTC。

#### 项目 / 素材库与素材 / 标签 / 数据集 / 标注 / 版本

（路径同前一版；素材相关增量如下。Folder→Library 见 `rename-folder-to-library`。）

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/libraries/{libraryId}/assets` | **仅** `library_visible=true`；`tagIds` 可选并集 |

| POST | `/libraries/{libraryId}/assets` | 上传；新 asset：`origin=upload`, `library_visible=true` |
| DELETE | `/assets/{assetId}` | 软删除；若被数据集或版本引用 → **409**；不删 Blob |
| GET | `/assets/{assetId}` | 含 `libraryVisible`, `origin`, `libraryId` |
| GET | `/assets/{assetId}/content` | 按 assetId 读字节（含非库可见）；**P0 内网免登录**；本地存储支持 `Range`/`206`；`Content-Disposition: inline` + filename |

#### 数据集 / 标注 / 版本（增量要点）

| 方法 | 路径 | 说明 |
|------|------|------|
| GET/POST/PATCH/DELETE | `/projects/{projectId}/classes` | 项目词表。同名 409；删除时仍被选用、标注引用或已入版本 → 409 |
| GET | `/projects/{projectId}/tags` | 标签用量分列 `dataset_count`、`asset_count`、`model_count`；仅统计未删数据集、库可见素材与未删项目模型上的有效关联 |
| GET / PUT | `/datasets/{datasetId}/tags`、`/assets/{assetId}/tags`、`/models/{modelId}/tags` | 共用词表；`{tag_ids: uuid[]}` 校验后覆盖各自挂载。模型标签写权限仅负责人 |
| POST | `/projects/{projectId}/datasets` | `{ name, enabledAnnotationTypes?: ["rect"] }`；默认启用当时项目词表的全部类别 |
| GET | `/projects/{projectId}/datasets` | 可重复 `tag_ids` 并集，仅查 `dataset_tags`，返回 `tags: [{id,name}]`；为兼容现有目录消费者保持数组契约 |
| GET | `/datasets/{datasetId}` | 含 `tags: [{id,name}]`、已启用 `classes: [{id,name,idx,color?}]`（id 为项目类别）、`enabledAnnotationTypes` |
| PUT | `/datasets/{datasetId}/classes` | `{ classIds: uuid[] }` 按顺序启用词表子集；请求停用但仍被本集标注引用的类别保留启用，响应含 `skippedDisableClassIds` / `skippedDisableNames`；其余按请求应用（200） |
| PATCH | `/datasets/{datasetId}` | 可改 `name` 和/或 `enabledAnnotationTypes` |
| PUT | `/datasets/{datasetId}/annotation-types` | `{ enabledAnnotationTypes }` 单独改启用类型（停用仍被引用 → 409） |
| GET | `/datasets/{datasetId}/assets` | 成员分页：`limit`/`offset`/`total`；可选 `mine`、`ann_status`、`class_id`（标注含该类，与其它筛选 AND）；纯 annotator 默认只见自己的；`status_counts`；本页 `preview_shapes`；`class_counts`（可见成员实例数 count>0 降序，不受 `class_id` 影响） |
| POST/DELETE/PATCH | `/datasets/{datasetId}/assets...` | 加入/移出/改 split 或 `assigneeUserId`（PATCH 分配仅 owner） |
| POST | `/datasets/{datasetId}/assignments` | `{ assetIds, assigneeUserId|null }` 批量分配/清空（仅 owner） |
| PUT | `/datasets/{datasetId}/assets/{assetId}/annotation` | shapes 每项必含 `type`；按启用类型 + Registry 校验 |
| POST | `/datasets/{datasetId}/versions` | 快照含 `enabled_annotation_types` |

#### 数据集导入

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/projects/{projectId}/dataset-imports` | multipart：YOLO zip + `datasetName` 或 `datasetId` + 可选 `profile`（detect/segment/obb/pose/classify） |
| POST | `/projects/{projectId}/ingests` | JSON：`media_root` / `yolo_root` / `datasetName|datasetId`；硬链接入库 Job（仅 owner） |
| GET | `/ingests/{ingestId}` | 加载任务状态、stats、error |
| GET | `/projects/{projectId}/ingests` | 入库记录分页 `limit`/`offset`/`total`（关页可再查） |
| GET | `/dataset-imports/{importId}` | 状态与 stats（含 profile） |
| GET | `/datasets/{datasetId}/imports` | 该数据集相关导入记录 |

成功响应示例字段：`{ importId, datasetId, status, stats: { images, reused, created, profile } }`。

#### 回溯

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/assets/{assetId}/lineage` | `{ origin, importId?, path?, tags, datasets[], versions[] }` |
| GET | `/versions/{versionId}/manifest` | 快照条目分页；可选 `ann_status` / `focus_asset_id`；附 `status_counts` |
| GET | `/projects/{projectId}/extract-jobs` | 项目抽帧任务分页；可选 `status` / `dataset_id` |
| POST | `/versions/{versionId}/apply-to-workspace` | 合并快照到所属数据集工作区（同 asset 覆盖标注→draft；缺则加入数据集；多余成员保留） |

#### 版本与导出

同前：发版写快照；导出只读快照 + 按 hash 取对象。因禁止删除被引用素材，导出不依赖「素材还在不在库里展示」。

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/versions/{versionId}/export` | body 可选 `{ profile }`（detect\|segment\|obb\|pose\|classify，默认 detect）；入队 `yolo_export`；产物 key=`…/exports/{version_id}_{profile}.zip` |
| GET | `/versions/{versionId}/export/download?profile=` | 下载对应任务类型 zip；尚未导出则 404 |

项目成员（含 viewer）可导出/下载。

### D7. YOLO 导出映射

- 目录：`{train,val,test}/images|labels/` + 根 `data.yaml`。  
- `labels/*.txt`：`cls cx cy w h` 归一化（由快照 `xyxy_abs` 换算）。  
- `data.yaml`：names 来自版本 `classes`；`train`/`val`/`test` 指向对应 images 相对路径。  
- **无框成员：固定写空 label 文件**（负样本；不跳过）。  
- **包内文件名**：不直接用 `assets.filename`（易重名/中文）。stem = `{asset_id 去横线前 8 位}_{安全化原 stem}`；冲突追加更多 id 位；扩展名跟原图。  
- zip 下载展示名：`{dataset}_{version}.zip`（ASCII 安全化）；BlobStore key 仍按 `exports/{version_id}.zip`。

**坐标分层（检测框；库 ≠ YOLO）：** 屏幕（`viewScale`/`pan`）→ 库内 `xyxy_abs` 原图像素 → 导出时 YOLO 归一化。图像尺寸以解码 `naturalWidth×Height` 为准；`fitScale` 整图适配、无滚动条。完整公式、几何字段、误区与代码入口见用户指南 **`docs/guides/标注坐标与存储转换.md`**（勿在多处复制长文）。

### D8. 鉴权与角色（P0 摘要）

**账号层**：`users`（username + password_hash）；`POST /auth/register|login` 发 JWT；前端 Bearer。注册 ≠ 进项目。

**项目角色**（membership.roles 集合，权限取并集）：

| 角色 | 允许 |
|------|------|
| owner（负责人） | 全权限含管成员、导入、发版、软删除（仍受引用保护）；**不能物理删除**；**创建项目者自动获得** |
| annotator（标注员） | 标注；读成员与内容；可抽帧/加入数据集；不可发版、不可管成员；导入默认仅 owner |
| viewer（只读） | 只读 |

赋角色方式：项目负责人在成员面板用对方**已注册用户名**邀请并勾选角色。一人可跨多项目；同一项目可多角色。

### D9. Docker 部署与后台任务扩展

#### P0 部署（api 与 worker 暂不拆容器）

```text
┌─────────────┐     ┌──────────────────────────────┐
│  web        │────▶│  api（单容器）                 │
│  nginx+React│     │  FastAPI + PG 队列消费者       │
└─────────────┘     │  （含 ffmpeg，抽帧/导出）      │
                    └───────────┬──────────────────┘
                                │
              ┌─────────────────┼─────────────────┐
              ▼                 ▼                 ▼
        ┌──────────┐    blob volume / MinIO   （无 Redis）
        │ postgres │←── jobs 表即队列（SKIP LOCKED）
        └──────────┘
```

| 服务 | 职责 |
|------|------|
| **web** | React 静态 + 反代 `/api` |
| **api** | FastAPI + 迁移 + **同容器内**跑 PG 队列消费者（镜像带 ffmpeg） |
| **postgres** | 元数据 + **任务队列**（`jobs`） |
| **minio**（可选） | 对象存储；也可用 volume |

P0 **不部署**独立 worker、**不部署** Redis。队列与状态均在 PostgreSQL。

#### 后台任务：PG 队列 + 可替换后端

长任务（抽帧、导出）**不要**堵在 HTTP 请求线程里同步干完；P0 用 **PostgreSQL 任务表**作队列（`FOR UPDATE SKIP LOCKED` + 租约），接口可日后换 Redis。

```text
JobService.enqueue(job_type, payload) → INSERT jobs(pending) → job_id
     │
     ├─ P0: PgJobBackend
     │      · 队列 = jobs 表；claim: SKIP LOCKED + lease
     │      · api 同容器内 poller/worker 线程执行 handler
     │      · 状态：pending/running/succeeded/failed + progress
     │
     └─ 以后可选: RedisQueueJobBackend 或独立 worker 容器
            · 同 JobBackend 接口；Compose 可加 redis / worker
```

| 约定 | 说明 |
|------|------|
| 抽象 | `JobBackend`：`enqueue` / （可选）`cancel`；**状态与队列以 DB `jobs` 为准** |
| P0 | `PgJobBackend`；`JOB_BACKEND=pg`；api 启动挂载消费者（可配置 poll 间隔/并发） |
| 租约 | `locked_by` + `lease_until`；过期可被其他消费者回收，避免僵尸 running |
| 显示名 | `jobs.name`；入队默认类型中文名（`app.jobs.labels`），可覆盖（如批量自动标注带数据集名）；列表/详情主展示 name |
| 并发上限 | `system_settings.jobs_config`：按类型限制同时 `running`（如 `assist_batch` / `model_train`，默认各 10，后台可改）；达上限时不再 claim 该类型的 **pending**，任务保持 `pending`（排队），**不**新增状态；过期 `running` 仍可回收。claim 事务内对受限类型 `pg_advisory_xact_lock` 后再 count+抢锁，避免多实例 TOCTOU 超限。**P0 单进程 worker 仍串行执行**（一次 claim 跑完再抢下一条）；上限主要约束多 API 副本 / 将来多 worker，而非单进程内并行 |
| HTTP | `POST` 创建任务立即返回 `job_id`；客户端轮询 `GET /jobs/{id}` |
| 扩展 | `JOB_BACKEND=pg\|redis`；切后端时 **不必改**抽帧/导出业务代码 |
| 拆分 worker | 同一套 handlers；以后 worker 容器只跑 consumer，api 只 `enqueue` |

**禁止：** 业务模块直接 `Thread`/`subprocess` 裸调、绕过 `JobService`；禁止再引入进程内「无 DB 队列」作为默认后端。

#### 以后拆分（预留，非 P0）

```text
api（只入队） → PG jobs 或 Redis → worker×N（ffmpeg + 同一 handlers）
```

默认可继续 `JOB_BACKEND=pg` 仅拆进程；若队列压力大再引入 Redis。web / postgres / blob 不变。
#### 数据卷

| 卷 / 桶 | 内容 |
|---------|------|
| `pgdata` | 数据库（含 job 状态） |
| `blobdata` 或 MinIO | video / frame / export |

#### Compose 示意（P0）

```yaml
services:
  web:
  api:        # FastAPI + in-process jobs + ffmpeg
  postgres:
  # minio:    # 可选
  # 以后: redis / worker
```

### D10. 产品级 UI / 体验（非简陋后台）

本产品是**日常工作台**（素材、抽帧审查、标注、版本），界面须达到**可交付甲方/内部正式使用**的完成度，而不是「能点通的脚手架页」。

#### 业界参考（可借鉴，不抄品牌）

**可以且建议参考**以 Roboflow 为代表的现代 CV 数据平台，以及 CVAT / Label Studio 等标注工具的**交互范式**，用于对齐「专业产品」预期：

| 宜参考 | 不宜照搬 |
|--------|----------|
| 上传视频 → 抽帧采样 → 当图片批标注的流程感 | Logo、配色商标、插画与营销落地页 |
| 数据集/批次浏览、来源与版本心智 | 对方专有组件或版权素材 |
| 标注台：画布为主、侧栏类别、快捷键、紧凑工具条 | 未授权复刻对方整站视觉体系 |
| 媒体网格、空态与进度的完成度 | 为像而像的装饰，忽略我们「审查删帧 / 版本血缘」差异 |

我方差异仍要做在自己的信息架构上：抽帧任务与审查、`memberSources`、不可变版本、帧→原视频第几帧等。参考的是**完成度与工具感**，产品仍是 LabelTrace。

#### 质量标准（P0 验收也看观感）

| 要求 | 说明 |
|------|------|
| 统一设计体系 | 颜色、字号、间距、圆角、阴影、状态色用 **CSS 变量 / Design Tokens** 一处定义，全站复用 |
| 专业工具气质 | 对齐业界 CV 平台水准：清晰层级、稳定栅格、克制装饰；**禁止**默认紫渐变、随意大圆角堆砌、空洞大空白凑版 |
| 字体 | 选用有辨识度的产品字体组合（中文 + 数字/英文），避免纯系统默认堆砌无层级 |
| 信息密度分档 | **浏览/管理**适中留白；**标注台 / 抽帧审查**偏紧凑，优先画布与缩略图 |
| 状态完整 | 空态、加载、进度（抽帧/导出 job）、错误、无权限均有设计，而非空白或裸 alert |
| 媒体呈现 | 视频/帧/图缩略图统一比例与占位；审查网格按时间排列且可读时间码 |
| 交互反馈 | 主按钮、危险删除、多选、快捷键有可见反馈；长任务有进度与可离开提示 |
| 响应式 | 桌面优先（标注/审查）；窄屏不崩，管理页可用 |
| 主题 | 默认 **light**，可切换 **dark**（见上节） |

#### 关键界面（须单独设计，禁止「表格 + 默认按钮」糊弄）

1. **项目 / 总览** — 入口与最近数据集/任务  
2. **素材库** — 左目录 + 中区分类型分页封面网格（视频 / 上传图；千级素材靠分页）；选中视频后右侧预览再抽帧；**frame 不进目录主列表**  

3. **抽帧与审查** — 挂在所选视频/任务下：参数 + **时间序缩略图网格** + 批量删除（高频页）  
4. **数据集** — 成员、来源摘要；成员来自素材库勾选图片 / **多选抽帧任务**批量加入保留帧；**不提供本页直接上传文件**；**工作区不展示划分/unassigned**  

5. **标注台（工作区）** — 画布为主、类别与快捷键、上下帧、源视频/帧号；**默认可编辑**，顶栏标明「工作区」  
6. **版本与导出** — 版本列表、diff 摘要；**「查看快照」**进入只读标注视图（路由带 `version=`，徽章「版本 · 只读」）；划分结果以版本快照为准；导出进度与下载可后置  
7. **发版门槛** — 全部成员标注 `ready` 后方可发版（唯一就绪态；`draft`/`in_review`/无记录不可）。数据集 `review_mode`：`off`（默认，交本张→`ready`）| `on`（交本张→`in_review`，owner 通过→`ready` / 驳回→`draft`）。发版时按 train/val/test 比例 + seed 随机划分并冻进快照；数据集支持移出成员（软删除成员行、不删文件）  
8. **应用到工作区** — 从版本只读视图可将快照**合并**进工作区：同 asset 覆盖标注（置 `draft`）、缺则加入数据集+写标、工作区多出的成员保留；不改版本快照  

#### 技术落点

- 先定 **tokens + 布局壳（顶栏/侧栏/内容）+ 基础组件皮肤**，再堆业务页。  
- 可用 headless 组件（如 Radix）保证无障碍与行为；**视觉必须定制**，不直接用组件库默认主题交差。  
- 标注画布（Konva）与壳层视觉统一（选中色、类别色板与 tokens 对齐）。  
- 建议产出轻量 **UI 规范一页**（色板、字号、关键页线框或高保真）再大规模写页面；可与实现并行迭代，但不得长期停留在无样式状态。

#### 主题

| 项 | 约定 |
|----|------|
| **默认** | **浅色工具风**（light） |
| **可切换** | 支持切换到**中性深色工具风**（dark）；用户偏好可持久化（localStorage / 用户设置） |
| 实现 | 两套 tokens（或同一 token 名下 light/dark 两套值），挂在 `data-theme` / `class` 上；组件不写死单色 |
| P0 范围 | 仅 light / dark 两套，不做更多品牌主题包 |

#### 非目标（避免过度）

- 不做营销落地页式大英雄区。  
- P0 不追求多主题商店；做好 light（默认）+ dark（可切换）即可。

## Risks / Trade-offs

- **[风险] 非库可见素材「找不到」** → 数据集成员列表与血缘必须可打开原图；文档说明导入不等于进素材库。  
- **[风险] 去重复用库内图时用户以为「又藏了一份」** → 复用不改 `library_visible`；stats 返回 `reused`。  
- **[风险] manifest JSONB 过大** → 超阈值拆 `version_items`。  
- **[取舍] 版本不复制 blob** → 必须靠引用禁止删除；P1 可考虑冷归档拷贝。  
- **[风险] 切换默认后端后旧文件仍在旧 backend** → Asset 必须持久化 `storage_backend`；读路径按记录路由，避免只认全局配置。  
- **[取舍] P0 不做自动跨后端搬迁** → 换存储时需运维拷贝或后续迁移任务。  
- **[取舍] P0 api 与 worker 同容器、PG 队列消费** → 无 Redis；重负载时拆独立 worker 容器即可，抽象不变。  
- **[风险] running 任务随进程崩溃卡住** → 靠 `lease_until` 回收 + 启动时扫描过期租约；失败写入 `error_message` 并打错误日志（见 D11）。  

### D11. 错误处理、日志与 DB 会话生命周期（实现硬规范）

**错误处理（禁止静默）：**

| 规则 | 说明 |
|------|------|
| 禁止 | 空的 `except:` / `except Exception: pass`；吞掉后无日志、无状态变更 |
| 边界 | HTTP 层统一异常映射（领域错误 → 4xx；未预期 → 500 + 日志）；任务 handler 失败 → `jobs.status=failed` + `error_message` |
| 对外 | 客户端可见 `detail`/`code`；内部堆栈只进日志；内网可将异常类型/摘要放入 `details` 便于排障 |
| 可恢复 | IO/外部依赖失败显式重试或失败终态，不假装成功 |
| 前端 | 禁止空 `catch`；API/业务失败须 `logError`/`logWarn`（`frontend/src/lib/log.ts`）并可 toast/空态；有意降级 MUST 注释理由，不可把失败伪装成空成功。见 rule `no-silent-errors` |

**日志（须能快速排错）：**

| 规则 | 说明 |
|------|------|
| 格式 | 结构化关键字段：`ts`、`level`、`logger`、`msg`、`request_id`、`user_id?`、`job_id?`、`job_type?`、`project_id?` |
| 请求 | 每个 HTTP 请求分配 `request_id`（响应头回传）；出入站记 method/path/status/latency |
| 任务 | enqueue / claim / succeed / fail 必须打日志；失败带 `exc_info` |
| 级别 | 业务拒绝用 warning；系统故障用 error；禁止用 print 代替 logger |
| 前端 | `api()` 非 2xx 在抛错前记 `api_error`（path/status/code）；页面降级 catch 记稳定 msg key |
| 敏感 | 不记密码、完整对象存储密钥；文件路径可记 storage_key |

**DB 会话 / 连接池（禁止用连接陪跑长任务）：**

| 规则 | 说明 |
|------|------|
| 原则 | SQLAlchemy 连接**只服务短查询/短事务**；禁止在持有 `Session`/连接期间做分钟级工作（ffmpeg、整目录硬链接、大文件读入内存、远程下载等） |
| Job claim | `PgJobBackend` claim（`FOR UPDATE SKIP LOCKED`）**MUST** 在 `commit` 后立刻 `close` 会话，再调用 handler；禁止 claim 会话跨越整个 job 执行 |
| HTTP 请求 | FastAPI `Depends(get_db)` 若随后有慢 IO/CPU：先读出所需字段、`expunge`/`commit`/`close`，再跑慢逻辑（如视频封面 ffmpeg）；或自管短会话（`fetch_poster_jpeg`） |
| 事件循环 | **禁止**在 `async def` 路由里直接跑同步慢 IO（整文件读盘、ffmpeg、大块 `store.put`）。二选一：① 整段用同步 `def`（Starlette 丢线程池）；② `await run_in_threadpool(...)`，且**勿把 Session 跨线程传递** |
| 封面 | 上传/入库路径应预写 `.poster.jpg`；`GET …/poster` 冷路径仅作兜底，并在线程池执行 |
| Handler 内 | 长任务可使用**单独** `SessionLocal()` 做进度 `commit`，但仍应避免无必要的超长未提交事务；进度更新可阶段性 commit |
| 池配置 | `create_engine` 使用显式 `pool_size` / `max_overflow`（P0 建议不少于 10+20）；`pool_pre_ping=True`；池耗尽表现为 `QueuePool ... connection timed out` → 其它接口（如 `/members`）500，须按泄漏排查而非只加大池 |
| 自检 | 新增「打开 Session → 慢操作 → close」路径时，问：慢操作期间连接是否已归还？若否 = 未完成。`async def` 内是否仍有同步慢调用？有 = 未完成 |

- **[风险] 赶功能导致 UI 简陋** → P0 验收含 D10 质量标准；先 tokens/壳层再堆页；审查与标注台优先投入视觉。  
- **[风险] 连接池耗尽** → 列表封面并发 ffmpeg + job claim 握连接会导致全站 API 超时；靠上表生命周期规则 + 封面缓存；见 rule `db-session-no-long-io`。

### D12. 按归属嵌套（设计与实现默认原则）

**默认：** 配置、客户端持久化、域模型表达 MUST 按对象归属关系嵌套；禁止把本属父子的字段拆成互不相关的扁平并列 key/字段，除非有书面例外理由。

**客户端持久化分区：**

| Key | 内容 | 为何独立 |
|-----|------|----------|
| `labeltrace.project` | 当前项目工作区「上次选中」单一 JSON | 租户边界；换项目整对象替换 |
| `labeltrace.session` | `{ token, user: { id, username } }` | 登录会话，非项目域 |
| `labeltrace.theme` | `light` \| `dark` | 设备 UI 偏好，非项目/会话域 |
| `labeltrace.annotateShortcuts` | 标注台可改快捷键覆盖（动作 id → 键位） | 设备操作习惯；与主题同属本机偏好，不进项目 |

**`labeltrace.project` 嵌套（与领域一致，可达 3～4 层）：**

```text
Project
├── library
│     └── current → Project（当前选中的素材库节点）
│           └── video → current 浏览上下文
│                 └── extractJobId → video
├── dataset → Project
│     ├── assetId（标注上次成员）
│     └── versionId → Dataset
└── assist → Project（标注台 AI 选型）
      ├── detectModelId
      └── segmentModelId
```

**级联：** 更换父级 id 时清空/替换其子树（换项目清 library+dataset+assist；换素材库清 video；换数据集清 assetId/versionId）。

**提示非真相：** localStorage 仅恢复提示；页面加载 MUST 经 API 校验 `project_id`（及必要的父子归属），不符则清空对应字段。深链以 URL 为准：项目域页面 MUST 为 `/p/:projectId/...`，子资源用 path/query（如 `?version=`、`?dataset=`）；拷贝地址栏在另一已登录浏览器打开 MUST 复现同一项目与对象；storage 不得压过 URL。

**实现：** `frontend/src/lib/workspaceStorage.ts`、`api.ts` session helpers；Cursor rule `ownership-nested-structure`。

- **[取舍] theme 不进 session** → 同设备未登录也应可切主题；账号级偏好若日后上云再议。  
- **[风险] 扁平 key 回潮** → code review / rule 拦；旧 key 只做一次性迁移删除。

### D13. 禁止推测性假设（明确字段，提前失败）

**动机：** 「服务器源目录」曾用共享挂载素材的 `source_abspath`、路径 dirname 兜底、数据集成员路径反推，导致非导入库/集误显示。根因是**用旁路数据猜测业务结论**。

**原则：**

1. 业务结论（归属、来源、能否操作）MUST 有**显式字段或显式关联**作唯一依据。  
2. 缺依据时：空展示 / 4xx / 可读错误；MUST NOT 静默猜。  
3. 共享可见（如 `library_assets`）≠ 主归属 / 导入来源。  
4. 入库时把结论写死（如 Asset.`source_root` = 当次 `media_root`/`yolo_root`），读取只信该字段；禁止再从绝对路径「剥」根目录。

**Cursor rule：** `no-speculative-inference`。与 D11「禁止静默吞错」、`no-silent-domain-create` 同族：不确定就暴露，不凑合。

- **[风险] 历史行无新字段** → 不回填猜测；旧数据不展示源目录，直至重新走显式入库写入。  
- **[取舍] 不写模糊兼容** → 短期少显示，换长期正确。

### D14. 列表默认分页

**原则：** 凡产品展示**可增长的一类对象**列表，API 与 UI MUST 分页（`limit`/`offset` + `total` 或等价游标）。默认页大小约 40–60，单次 `limit` 上限宜 ≤200。禁止无界 `.all()` 铺格子，禁止用很大固定 limit 且无翻页冒充完成。

**已覆盖先例：** 素材库目录素材、抽帧候选帧、数据集「从素材库加入图片」。

**须分页的主路径：** 数据集成员、标注台胶片（含版本快照）、按标签筛出的素材、项目/数据集版本列表、项目入库记录、项目级抽帧任务列表等。

**允许不分页（须注明理由）：** 项目成员、YOLO 类别词表、标签名、标注类型枚举、单层子库目录、**单视频**下抽帧任务元数据条（通常个位数）；突变接口返回「本次涉及行」。

**Cursor rule：** `list-pagination`。

- **[风险] 旧客户端假定数组成员** → 列表 GET 统一 Page 形态；测试与前端同步改。  
- **[取舍] 标注台不全量载入** → 「下一张未标注」与筛选走服务端 `ann_status` + 翻页，不用本地扫全表。

## Migration Plan

- 绿库按表草案创建。  
- 日后「提升进素材库」：设 `library_visible=true` 并指定 `library_id`。  
- 标签分组：`tags.group_id` 可空升级。  
- 新增存储后端：实现 `BlobStore` 并注册 backend id，无需改领域表结构（除非新增 id 枚举校验）。

## Open Questions

1. ~~库内坐标用 `xyxy_abs` 还是归一化？~~ **已定：`format=xyxy_abs`（像素绝对坐标 `[x1,y1,x2,y2]`）**；导出 YOLO 时再归一化。  

2. ~~标注 GET 无记录时 `404` 还是空 `draft`？~~ **已定：返回空 draft（200）**，便于标注台。  
3. ~~annotator 是否允许发版 / 导入 / 抽帧？~~ **已定：annotator 可抽帧与标注；发版仅 owner；导入延后。角色名由 admin 更名为 owner。**  
4. ~~导入到**已有非空**数据集时：合并、拒绝，还是仅允许空集/新建？~~ **已定：P0 仅新建或空数据集；非空拒绝 422。**  

5. ~~对象存储是否 P0 就做浏览器直传（presign），还是一律经 API 中转？~~ **已定：一律经 API。**  
6. ~~UI 底座：Radix + 自研皮肤，或其它 headless？~~ **已定：自研 tokens + CSS 组件皮肤（无默认后台主题）；P0 未引入 Radix。**  
7. ~~默认抽帧策略？~~ **已定：仅手动触发；UI 默认 stride=30，API 可传 stride/interval；样例/验收常用 stride=5。**  
8. ~~frame 审查删除后 GC？~~ **已定：前台软删除保留 blob；物理删除对象仅后台，无单独 GC。**

### 11.3 接口核对摘要（主体已实现）

| 区域 | 结论 |
|------|------|
| 项目/成员 | `POST/GET /projects`、`GET/POST .../members`、`PATCH .../members/{userId}`；viewer 写操作 403；发版/管成员仅 owner |
| 素材库/素材 | libraries CRUD；`POST/GET .../assets`；content RFC5987；删除引用 409 |
| 抽帧 | `POST .../extract-jobs`；frames 时间升序；batch-delete → `discarded_count` |
| 数据集 | `POST/GET .../datasets`（含列表）；成员/from-extract；不可直接加 video |
| 标注 | PUT/GET shapes+`type`；空 draft 200；未启用类型 422 |
| 版本 | 发版快照+`member_sources`+diff；manifest 只读；发版后改工作区不影响版本 |
| 血缘 | `GET .../lineage`；frame 含 parentVideoId/frameIndex |
| 导出 | `POST/GET .../versions/{id}/export`（YOLO zip）已实现 |
| 导入 | `POST .../dataset-imports` multipart YOLO zip；GET 状态 / 列表 |

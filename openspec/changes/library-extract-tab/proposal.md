# Change: 侧栏「素材(抽帧)」+ 任务可命名

## Why

审查候选帧原先依赖素材库内「抽帧」Tab 或逐个打开视频弹层。用户希望项目级一处浏览全部抽帧结果（按库/任务筛选），且不与素材库视频/图片 Tab 形成双入口。任务仅显示 id/参数难辨认，需要可改名的显示名。

## What Changes

- 侧栏「素材」下增加 **素材(抽帧)**（`/extract-frames`）：项目级抽帧结果分页列表 + 筛选 + 预览 lightbox
- **移除**素材库「抽帧」Tab（`browseKind` 仅 video|image）
- `GET /projects/{id}/extract-frames`（`library_id?`、`extract_job_id?`、分页）
- `frame_extract_jobs.name` 可空显示名；创建时给默认名；支持 PATCH 改名（视频弹层仍可审查/改名）
- 数据集「从抽帧加入」等列表展示名称

## Capabilities

### New Capabilities

- `library-extract-browse`: 侧栏抽帧素材浏览与任务命名

### Modified Capabilities

- `video-ingest`: 补充任务命名与项目级抽帧浏览路径（帧仍不进素材库目录主列表）

## Impact

- API：`GET .../extract-frames`；`ExtractJobOut` / 项目级列表含 `name`；`PATCH /extract-jobs/{id}`
- DB：`frame_extract_jobs.name`（已有迁移）
- UI：`ExtractFramesPage`、`AppShell`、`LibraryPage`、workspace `browseKind`
- 指南：侧栏「素材(抽帧)」路径

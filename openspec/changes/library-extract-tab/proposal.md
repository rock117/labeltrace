# Change: 素材库「抽帧」Tab + 任务可命名

## Why

审查候选帧目前要逐个打开视频弹层；用户希望在素材库语境下一处浏览本库相关抽帧任务。任务仅显示 id/参数难辨认，需要可改名的显示名。

## What Changes

- 素材库浏览增加 **抽帧** Tab（与视频/图片并列，非侧栏同级入口）
- 列表为本库可见视频上的抽帧任务（分页）；点选后同页审查候选帧
- `frame_extract_jobs.name` 可空显示名；创建时给默认名；支持 PATCH 改名
- 数据集「从抽帧加入」等列表展示名称

## Capabilities

### New Capabilities

- `library-extract-browse`: 素材库抽帧 Tab 与任务命名

### Modified Capabilities

- `video-ingest`: 补充任务命名与库内抽帧浏览路径（帧仍不进目录主列表）

## Impact

- API：`ExtractJobOut` / 项目级列表含 `name`；`PATCH /extract-jobs/{id}`；项目列表可按 `library_id` 筛
- DB：`frame_extract_jobs.name`
- UI：`LibraryPage`、workspace `browseKind`
- 指南：素材库抽帧路径

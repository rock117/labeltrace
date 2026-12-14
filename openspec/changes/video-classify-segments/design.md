# Design: video-classify-segments

## Context

- 可标注成员仍是 `image` / `frame`；YOLO classify 导出为 ImageFolder。
- 视频段是「意图与来源」；训练真相是采样后的 frame + 按段 `class_ids` 写出的多条 `classification`（与图片整图多标签一致）。
- `JOB_BACKEND=pg`；抽帧在 handler 内，claim 后立即还 DB 连接。

## Decisions

### D1. 表 `video_classify_segments`

| 字段 | 含义 |
|------|------|
| id | PK |
| dataset_id | 目标数据集 |
| video_asset_id | 源视频 |
| class_ids | JSONB：本段全部类别 id（≥1，去重保序） |
| class_id | 与 `class_ids[0]` 同步 → project_classes（兼容旧读法/索引） |
| start_ms / end_ms | 时间范围 |
| frame_stride | 段内每隔 N 帧取 1 帧，默认 1（逐帧）；无数量上限 |
| status | `draft` \| `sampling` \| `ready` \| `failed` |
| stats / error_message | 计数与失败原因 |
| job_id | 可选 jobs 引用 |
| created_by / created_at | 审计 |

唯一性：同 `(dataset_id, video_asset_id)` 下区间不重叠（应用层校验；必要时排除约束后续再加）。同一时段多类写在同一段的 `class_ids`，不拆成重叠段。

### D2. 采样

- Job type：`video_classify_sample`，payload：`segment_id`。
- ffmpeg：`-ss` / `-to` + `select=not(mod(n\,frame_stride))`（段内按帧步长），落盘 jpg → BlobStore；**无** max_frames 截断。
- 创建 `Asset(media_kind=frame, parent_video_id, frame_index, origin=extract, library_visible=false)`；`classify_segment_id` 逻辑字段（列或 stats 列表；P0 用列便于追溯）。
- `DatasetAsset` + Annotation `shapes.items=[{type:classification, classId}, …]`（段上每个类一条），`status=submitted`。
- 已 `ready` 的段：P0 **拒绝删除**（避免悬空来源）；`draft`/`failed` 可删。

### D3. API（草案）

- `GET/POST /datasets/{id}/video-classify-segments`
- `PATCH/DELETE /video-classify-segments/{id}`
- `POST /video-classify-segments/{id}/sample`
- 列表可按 `video_asset_id` 过滤

### D4. UI

路由：`/annotate/video?dataset=&video=`。

**入口（视频优先）：** 素材库视频右键/⋯ →「视频分类」→ 弹层选集（仅 `classification` 已启用；默认 `labeltrace.project.dataset` 若仍属本类）→ 带 `video` 进入。数据集详情顶栏不提供入口。

布局：左视频列表（项目库可见 video）· 中播放器+时间轴 · 右类别（粘性选中）+ 段列表。

交互原则：

1. **先选类别**，再打点建段：`开始标注` 记下当前播放头时间；`结束标注` 记下当前时间为终点并建段（**必须严格晚于起点**，不对调；若否提示且不建段）；`取消开始标注` 清除起点与进行中状态。播放或暂停均不影响按钮可用性。按钮态：未开始时仅「开始」可用（需已选类）；已开始时「开始」禁用，「结束 / 取消」可用。
2. 时间轴展示段与进行中区间；点空白轴跳转或拖动 scrub。草稿/失败段可拖左右端点改时间；已入库/入库中不可拖，点段仅选中并跳转。纠错：草稿/失败可删后重建，或右侧列表 **右键 → 增删分类**（`classIds` 至少一个）。右侧类别条 **只** 增删「下一段 / 正在标注的这一段」的类别集合（可多选），**不得** 因点类别而改已建段。开始后到结束前仍可增删该集合。
3. Space 播放/暂停；一组**后退/前进**（`,`/`.` 或 ←/→）按本机可配步长**瞬间跳转**后暂停（不连续播放）；步长单位用切换钮在秒/帧间切换（默认秒）；Delete 删未采样段
4. 「采样并加入数据集」仅作用于当前段；进行中态跟按钮走（`useActionPending`）
5. 与检测标注台分离，无框工具条

## Risks

- 长视频逐帧采样帧过多 → 默认 `frame_stride=1`，用户可调大步长（如 5/10）；产品不设硬上限，长段依赖超时与磁盘空间
- 重叠校验半开区间 `[start, end)` 写清，避免边界双属

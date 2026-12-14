## Why

视频分类划段后需逐段点「采样并加入数据集」，长片多段成本高；采样前也缺少张数预估，易误抽爆量。P0 补齐批量确认入库与预估，仍保持显式入库（不自动抽帧）；同一时间段可多个整图类。

## What Changes

- `GET …/sample-estimate`：按数据集+视频派生草稿/失败段的预估帧数（显式用视频 `fps`/`duration`；缺元数据则 `estimated_frames=null`）。
- `POST …/sample-drafts`：服务端范围入队该视频下全部 `draft|failed` 段（可选统一 `frame_stride`）；禁止前端拼 id 列表。
- 工作台：主按钮「确认入库：全部草稿」+ 预估文案；单段入库保留为次要。
- 一段可多类（与图片整图多标签一致，见 `video-classify-segments`）；不做类目层级。

## Capabilities

### New Capabilities

- （无独立 capability 名；扩展 `video-classify`）

### Modified Capabilities

- `video-classify`：批量采样草稿 + 预估

## Impact

- 后端：`video_classify` 服务/API；jobs 仍为既有 `video_classify_sample` 每段一 job
- 前端：`VideoClassifyPage`
- 文档：`docs/guides`

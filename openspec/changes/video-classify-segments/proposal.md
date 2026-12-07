# Proposal

## Why

YOLO 整图分类（classify）需要按类别归图，但甲方素材多为长视频。用户希望在时间轴上把「某一段」标成一个类别，再展开成可训练图片，而不是先整段抽帧再逐张点类。现有标注台只服务 image/frame 几何与整图多标签，不能直接表达视频时间段单标签。

## What Changes

- 新增**视频分类段**能力：在启用了 `classification` 的数据集上，对项目内视频标注时间段，**每段恰好一个类别**。
- 用户确认后按间隔采样帧 → 加入数据集 → 自动写入单条 `classification` 标注；随后走现有发版与 classify 导出。
- 独立「视频分类」页面：主入口为素材库视频菜单；先选集再进页；页内先选类别，再「开始 / 结束 / 取消开始」打点建段；交互以视频优先、简洁为目标。
- **不**在 video 上画检测框；**不**把 video 本身当作 YOLO classify 成员导出。

## Capabilities

### New Capabilities

- `video-classify`: 视频时间段单标签分类、采样并加入数据集与产品 UI

### Modified Capabilities

- `datasets`: 启用 classification 的数据集可进入视频分类入口（行为补充）
- `annotation`: 明确视频段分类与整图多标签 classification 的边界（段强制单类）

## Impact

- 后端：新表 `video_classify_segments`、API、异步采样任务（JOB_BACKEND=pg）、ffmpeg 按时段抽帧
- 前端：新路由页面；数据集页入口；指南文档
- 导出：复用现有 classify ImageFolder，无新剖面

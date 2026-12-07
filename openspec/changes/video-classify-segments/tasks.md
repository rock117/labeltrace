## 1. 数据与采样

- [x] 1.1 新增 `video_classify_segments` 模型（一文件一表+注释）与 Alembic 迁移
- [x] 1.2 `assets` 增加可空 `classify_segment_id`（逻辑指向段，注释+迁移）
- [x] 1.3 ffmpeg：支持按 `[start_ms, end_ms)` + `frame_stride`（每隔 N 帧）抽帧，无上限
- [x] 1.4 Service：创建/改/删段（重叠校验、classification 启用校验）；采样任务写入帧+加入数据集+单条 classification
- [x] 1.5 注册 Job handler `video_classify_sample`；API CRUD + sample

## 2. 产品 UI

- [x] 2.1 路由 `/annotate/video`：播放器、开始/结束/取消标注打点、粘性类别、段列表、采样进行态
- [x] 2.2 素材库视频菜单「视频分类」+ 选集弹层；去掉数据集顶栏入口
- [x] 2.3 `docs/guides` 补一小节操作说明

## 3. 验收

- [x] 3.1 手工或测试：建段 → 采样 → 成员带 classification → 可发版导出 classify

# Tasks

## 1. YOLO ONNX 解码 + 目录 xal_type

- [x] 1.1 `assist_models` 增加可空 `xal_type`（模型注释 + Alembic COMMENT）；预设安装写入；`ResolvedAssistWeight` / `get_assist_detector` 透传；`alembic upgrade` 或迁移单测可过
- [x] 1.2 扩展 `yolo_onnx`：按张量形状（+ 可选 xal_type）解码 v5/v6/v7、v8 系、v10 end2end；无法识别时 ValidationAppError + 日志；单测覆盖三种假 ORT 输出
- [x] 1.3 更新 `docs/guides/智能标注模型说明.md` §1.2/§1.3：写明布局分支与实测注意

## 2. SAM1 族点选

- [x] 2.1 实现 SAM1 / MobileSAM / EdgeSAM 兼容点选后端（或薄封装复用现有点选契约）；单测或脚本点选出框/多边形
- [x] 2.2 将对应 presets `runnable=true`；安装路径与双文件约定与后台一致；指南同步

## 3. DETR 族与 YOLO-seg

- [x] 3.1 至少一种闭集 DETR/RT-DETR（或 D-FINE）ONNX/Torch 检测适配 + 本图建议通路测通
- [x] 3.2 YOLO-seg → 多边形建议（数据集启用 polygon 时）；未启用则可读错误或外接框回退（与指南一致）；单测假输出
- [x] 3.3 更新 presets `runnable` 与指南 §1–§3；相关 API/预设安装测试绿

## 4. YOLO-obb / YOLO-cls 建议

- [x] 4.1 ONNX（及 `.pt` 若顺手）解码 obb → `cx,cy,w,h,angle(度)` 建议；数据集启用 `obb` 时可接受；未启用则可读拒绝或回退轴对齐 rect（与指南一致）；单测假输出
- [x] 4.2 ONNX（及 `.pt`）分类 → `classification` 建议；启用 `classification` 时可接受；侧栏可见；单测假输出
- [x] 4.3 标注台建议叠层绘制旋转框；分类建议在侧栏展示；presets `runnable` + 指南同步

## Workflow follow-up

- Archive `assist-inference-expand` after review
- Optionally archive lingering `ai-assist-annotate` verify task separately

# Design

## Context

现有检测路径：`resolve_assist_weight` → `get_assist_detector` → `YoloOnnxDetector` / `YoloPtDetector`。ONNX 后处理假定 Ultralytics v8 `(84|85, N)`。官方预设安装不持久化 `xal_type`。点选仅 SAM2 双 ONNX。产品契约（建议层、接受写入）保持不变。见 proposal.md Why。

## Goals / Non-Goals

**Goals:**

- ONNX 检测按布局分支解码（v5 系 objectness、v8 系、v10 end2end），优先张量形状推断，目录 `xal_type` 可覆盖
- 预设安装写入 `assist_models.xal_type`；解析链路透传给检测器
- 分阶段接入 SAM1 族点选、DETR 族框、YOLO-seg 多边形；`runnable` 与后端同步
- 失败可观测；DB 会话不绑推理

**Non-Goals:**

- Remote/VLM、pose/obb/track、OCR、视频 SAM
- 改标注台主交互或建议 API 形状（除 polygon 建议在已启用类型下）

## Decisions

1. **解码策略：形状优先 + `xal_type` 提示**  
   - `(C, N)` 且 `C ∈ {4+nc…}` 小、`N` 大 → v8  
   - `(N, 5+nc)` → v5/v6/v7（score = obj × class）  
   - `(N, 6)` 且 `N` 较小（如 ≤300）→ v10 xyxy+score+cls，跳过 NMS  
   - `xal_type` 在 `yolov10` / `yolov5` 等明确时覆盖歧义  
   - 备选：只信 `xal_type` → 上传无类型时失败；形状推断更稳

2. **`assist_models.xal_type` 可空列**  
   - 预设安装从 `presets.json` 写入；upload/ml_model 可空（形状推断）  
   - 不把类型塞进 description

3. **后端模块边界**  
   - 检测：扩展 `yolo_onnx`；DETR 等新文件 `rtdetr_onnx.py` 等，工厂按 `xal_type`/后缀选  
   - 分割：SAM1 新模块，点选 API 不变；YOLO-seg 走 suggest-image 输出 polygon items

4. **`runnable` 与能力对齐**  
   - 仅当对应后端落地后改 `true`；已 runnable 的 YOLO det 保留，靠解码分支提高成功率

## Risks / Trade-offs

- [误判布局] → 打日志含 shape/`xal_type`；用户可改用 `.pt`  
- [YOLO-seg 默认数据集无 polygon] → 仅当 `enabled_annotation_types` 含 polygon 才出多边形，否则外接框或明确错误  
- [SAM1 权重体积] → 继续走既有 Job 下载，不占 DB 会话

## Migration Plan

1. Alembic 加 `xal_type`；已装 preset 可用 slug 回填或下次重装  
2. 部署后先解码分支，再逐步打开更多 `runnable`  
3. 回滚：列可空，旧代码忽略即可

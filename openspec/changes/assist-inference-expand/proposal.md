# Proposal

## Why

官方目录里大量 YOLO 变体已标 `runnable`，但检测 ONNX 后处理只按 YOLOv8 布局解码；v5/v6/v7/v10 等布局不一致时会静默出空框或错框。同时 §3.1 清单里的 SAM1 点选、DETR 族框建议、YOLO-seg 多边形建议仍未接入，目录「可启用」语义需要与真实推理能力对齐并逐步扩容。

## What Changes

- 扩展 YOLO ONNX 后处理：按输出张量布局（并可选用目录 `xal_type`）分支解码 v5/v6/v7、v8/v9/11/12、v10 end2end
- 目录项持久化 `xal_type`（官方预设安装时写入），解析权重时传给检测器作解码提示
- 后续同 change：SAM1/MobileSAM/EdgeSAM 点选后端；RT-DETR/D-FINE 等闭集框检测；YOLO-seg → polygon 建议（数据集启用 polygon 时）
- 更新 `docs/guides/智能标注模型说明.md` 与 `runnable` 标记，使「可启用」与已实现后端一致
- **不**纳入 Remote/VLM、pose/obb/track、OCR 等（仍按指南高难度档另立项）

## Capabilities

### New Capabilities

- `assist-inference-backends`: 辅助标注推理后端能力边界——按模型族选择 ONNX/Torch 适配、输出映射为现有建议契约（框 / 点选轮廓 / 多边形），以及目录 `runnable` 与真实可跑后端对齐

### Modified Capabilities

- （无主库 `openspec/specs/`；行为以本 change 与既有 `ai-assist-annotate` / `admin-ops-console` 增量为准）

## Impact

- `backend/app/assist/yolo_onnx.py` 及检测器工厂；`assist_catalog` / `assist_models` / 预设安装
- Alembic：`assist_models.xal_type`
- 官方 `presets.json` 的 `runnable` 与指南 §1–§3
- 标注台契约不变（仍 suggest-image / suggest-click / batch）；扩展输出类型时须校验 `enabled_annotation_types`

# Proposal

## Why

闭集检测（YOLO / RT-DETR）只认训练词表，长尾类别或临时换类名时要重训或硬映射。目录已有 GroundingDINO 量化 ONNX 预设，但 `runnable=false`、推理未接；标注台也无文本提示入口。需要开放词汇「文本 → 框建议」，与现有「建议层 → 显式采纳」路径对齐，并与图片整图多标签一样支持按类名落到项目词表。

## What Changes

- 本图建议支持可选 **文本提示**（`prompt`）：选用 `xal_type=grounding_dino`（及同类开放词汇检测）时 MUST 提供或可由系统用项目类别名拼出默认提示。
- 本地接入 GroundingDINO 量化 ONNX 推理（对齐 X-AnyLabeling `grounding_dino` 契约），经现有 `local` AssistInferenceProvider → 建议层；采纳规则与闭集检测相同。
- 官方预设中可跑的 GroundingDINO 项标为 `runnable`，安装启用后标注台可选。
- 标注台：选中开放词汇检测模型时露出提示词输入（默认可拼项目类名；可手改）；未选此类模型时行为与现网一致（无强制 prompt）。
- **不做**（本 change）：Grounding+SAM2 管线、远程 VL Grounding API、视频时间轴、强制批量用开放词汇（批量 MAY 复用同一 prompt，P0 以本图为主）。

## Capabilities

### New Capabilities

- （无；行为挂在既有 AI 辅助能力下）

### Modified Capabilities

- `ai-assist`：本图建议增加开放词汇文本提示；Grounding 类模型可跑并写入建议层
- `assist-inference-backends`：新增 `grounding_dino` 本地 ONNX 后端与可启用约定

## Impact

- 后端：`assist/` 新引擎、`AssistDetector`/`suggest-image` 传 `prompt`、presets `runnable`、测试
- 前端：`AnnotatePage` 本图建议区提示词 UI（可发现：有输入框，非悬停才知）
- 文档：`docs/guides/智能标注模型说明.md`、必要时 AI 辅助相关指南
- 依赖：本地 ONNX Runtime + 文本侧 tokenizer/编码（与 XAL 量化包契约对齐；细节见 design）

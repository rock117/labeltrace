# Proposal

## Why

标注台已有手动几何与效率交互，但缺少画布内 **AI 辅助**（智能点选、本图建议、批量预标）。此前刻意不做「智能辅助」；现纳入范围，且须走 **真实推理**（禁止 mock），交互与推理路径对齐 X-AnyLabeling 的 auto_labeling（ONNX YOLO + SAM2），与侧栏「模型 / 训练 / 推测」产品模块分离。

## What Changes

- 标注台增加 AI 辅助入口：**智能点选**、**本图建议**、**批量预标**，共用「建议层 → 显式采纳 → 工作区 shapes」流程。
- 后端新增 Assist 推理服务：参考 X-AnyLabeling，用 **onnxruntime** 跑内置/可配置权重（YOLO 检测、SAM2 点选）；权重可本地缓存或按配置路径加载，**不依赖** `ml_models` 注册表。
- 本图建议与智能点选：低延迟 API（读 Blob → 推理 → 返回建议；不长占 DB 连接）。
- 批量预标：异步 Job（`assist_batch`），结果按成员落入建议存储；胶片条可见「有建议」提示。
- 只读版本快照模式不提供 AI 辅助。
- 更新 annotation 相关约定：工具栏含 AI 工具；建议未采纳前不改发版就绪态。
- **不做**：把 X-AnyLabeling 整仓迁入；不做 Qt UI；不做视频 track / AMG 全图自动分割全家桶；不把推测 Run 页结果自动写进标注台。

## Capabilities

### New Capabilities

- `ai-assist`：标注台 AI 辅助（点选 / 本图 / 批量）、建议层生命周期、工具栏入口、真实 ONNX 执行器与配置（与人工标注共用 shapes 校验；不自动 `ready`）

### Modified Capabilities

- （无）主库 `openspec/specs/annotation` 尚未落地；bootstrap 内「不做模型辅助」措辞在实现任务中直接改正文，避免对不存在主 spec 做 MODIFIED

## Impact

- 后端：新 API / job handler；可选依赖 `onnxruntime`、`opencv-python-headless`、`numpy`；权重目录与下载缓存配置；BlobStore 读图
- 前端：`AnnotatePage` / `AnnotatorCanvas` 工具与建议层 UI
- 配置：`ASSIST_WEIGHTS_DIR`、检测/分割默认模型 id、device（cpu/cuda）
- 文档：`docs/guides/` 补 AI 辅助用法与权重准备
- 与 `model-train-infer` 边界：项目训练模型可后续作为检测权重来源之一，本 change 不强制绑定

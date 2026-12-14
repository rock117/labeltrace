# Spec Delta

## ADDED Requirements

### Requirement: GroundingDINO 本地开放词汇检测后端
系统对目录 `xal_type=grounding_dino` 且已实现的本地量化 ONNX 权重 MUST 能按文本提示做开放词汇检测，将结果解码为轴对齐框建议（绝对像素 + 短语类名 + score）。推理 MUST 在归还 DB 会话之后执行。权重缺失、文本编码失败或张量布局无法识别时 MUST 返回可读错误并记日志，禁止静默空成功。

#### Scenario: 已启用 Grounding 权重本图出框
- **GIVEN** 超管已安装并启用 runnable 的 GroundingDINO 预设（或等价上传且 `xal_type=grounding_dino`）
- **WHEN** 本图建议携带合法 `prompt` 且 conf 过滤后有候选
- **THEN** 建议层含对应 xyxy 框；接受路径与闭集框建议相同

#### Scenario: 权重不可用
- **WHEN** 所选 Grounding 模型权重文件不存在或损坏
- **THEN** 建议失败并提示需准备权重，不写入建议

### Requirement: grounding_dino 可标 runnable
在平台已实现 `grounding_dino` 推理路径后，对应官方预设 MUST 可标为 `runnable=true`，允许「下载并启用」进入标注台检测选型。`grounding_sam2` 及未实现的 VL/远程 Grounding 预设本阶段 MUST 保持 `runnable=false`（可浏览/有条件下载，不可当可跑引擎启用）。

#### Scenario: GroundingDINO 预设可启用
- **WHEN** 超管对已标 runnable 的 GroundingDINO 预设执行下载并启用
- **THEN** 目录项 `enabled` 且标注台检测下拉可选

#### Scenario: grounding_sam2 仍不可启用
- **WHEN** 用户对 `runnable=false` 的 grounding_sam2 预设请求下载并启用
- **THEN** 拒绝并说明推理未接入

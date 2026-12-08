# Spec Delta

## Purpose

定义 LabelTrace 辅助标注推理后端的能力边界：按模型族正确解码权重，将结果映射为现有「建议」契约，并使官方目录「可启用」与真实可跑后端一致。

## ADDED Requirements

### Requirement: YOLO ONNX 按布局正确解码
系统对 YOLO 系单文件 `.onnx` 检测 MUST 按输出张量布局（并可选用目录中的 `xal_type`）解码为轴对齐框建议，覆盖至少：带 objectness 的 v5/v6/v7 布局、无 objectness 的 v8/v9/11/12 布局、以及 end2end 的 v10（xyxy+score+class，无需 NMS）。布局无法识别时 MUST 返回可读错误并记日志，禁止静默空成功冒充「无目标」。

#### Scenario: v8 风格输出出框
- **WHEN** 检测权重输出为 Ultralytics 常见 `(4+nc, N)` 或等价转置，且有高于 conf 的候选
- **THEN** 本图建议或批量预标得到对应 xyxy 建议框

#### Scenario: v5 风格 objectness 输出出框
- **WHEN** 检测权重输出为 `(N, 5+nc)`（含 objectness）且 objectness×class 高于 conf
- **THEN** 同样得到正确缩放后的建议框，而非因按 v8 解析导致空结果或错框

#### Scenario: v10 end2end 输出出框
- **WHEN** 检测权重输出为 end2end `(N, 6)`（xyxy、score、class）且 score 高于 conf
- **THEN** 得到建议框且不因多余 NMS 丢光有效框

### Requirement: 目录持久化推理类型提示
官方预设安装进 `assist_models` 时，系统 MUST 持久化该预设的 `xal_type`（可空仅对非预设来源）。解析检测权重时 MUST 将该提示提供给推理后端；上传等无类型来源 MAY 仅依赖张量形状推断。

#### Scenario: 预设安装带上 xal_type
- **WHEN** 超管将 runnable 的官方 YOLO 预设下载并启用
- **THEN** 目录项保存对应 `xal_type`，后续本图建议可按该类型参与解码选择

### Requirement: runnable 与后端对齐
官方目录项标为 `runnable=true` MUST 仅当平台已实现对应该 `xal_type`（或明确约定的兼容族）的推理路径。未实现族 MUST 保持 `runnable=false`，允许浏览/复制/有条件下载权重，但 MUST NOT「下载并启用」进标注台引擎。

#### Scenario: 未实现类型不可启用
- **WHEN** 用户对 `runnable=false` 的目录项请求下载并启用
- **THEN** 拒绝并说明推理未接入

### Requirement: 扩展后端仍走建议契约
新增的闭集检测（如 DETR 族）与实例分割头（如 YOLO-seg）MUST 仍写入建议层，用户接受前 MUST NOT 进工作区 shapes。点选类 SAM1 变体 MUST 复用智能点选入口。YOLO-seg 多边形建议仅在数据集启用 polygon（或产品约定的回退为外接框）时可用；类型不满足时 MUST 可读拒绝或回退策略在指南中写明。

#### Scenario: 新检测后端本图建议
- **WHEN** 已启用且后端已实现的非 YOLO 闭集检测模型对本图建议
- **THEN** 返回框建议，接受后写入与 YOLO 相同的工作区路径

### Requirement: YOLO-obb 旋转框建议
系统对本图/批量预标在使用已实现的 YOLO-obb 权重时 MUST 产出 `type=obb` 建议（含 `cx,cy,w,h,angle`，角度为度）。数据集启用 `obb` 时用户接受 MUST 写入工作区 obb shapes。未启用 `obb` 时 MUST 可读拒绝，或按产品约定回退为轴对齐 `rect`（须在指南写明）。

#### Scenario: 启用 obb 时接受旋转框
- **WHEN** 数据集启用 `obb` 且本图建议含旋转框项，用户接受
- **THEN** 工作区 shapes 增加对应 `obb` 几何

### Requirement: YOLO-cls 整图分类建议
系统对本图建议在使用已实现的 YOLO-cls（或等价分类）权重时 MUST 产出 `type=classification` 建议（含映射后的 `classId` 或 `labelHint`）。数据集启用 `classification` 时接受 MUST 写入工作区 classification shape；未启用时 MUST 可读拒绝。

#### Scenario: 启用 classification 时接受分类建议
- **WHEN** 数据集启用 `classification` 且本图建议含分类项，用户接受并已有 classId
- **THEN** 工作区含对应 classification shape

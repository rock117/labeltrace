# Spec Delta

## ADDED Requirements

### Requirement: 开放词汇本图建议须带文本提示
系统对本图建议在选用开放词汇检测模型（目录 `xal_type` 为 `grounding_dino` 或产品约定的同类）时，MUST 接受非空文本提示 `prompt`（用户输入或服务端用本数据集启用类别名按约定分隔符拼接的默认提示）。闭集检测模型 MUST NOT 因缺少 `prompt` 而失败。开放词汇模型在 `prompt` 为空且无法生成默认提示时 MUST 可读拒绝，禁止静默空成功。建议仍写入建议层，用户接受前 MUST NOT 进工作区 shapes；类名/短语与项目类别按名称匹配映射 `classId`，对不上时接受前须选类（与闭集建议一致）。

#### Scenario: 带提示词出框建议
- **WHEN** 用户选用已启用的 GroundingDINO 类模型，填写提示如 `helmet . glove`，对本图发起建议且权重可用
- **THEN** 返回框建议（含 score 与短语类名/`labelHint`），画布叠建议层；未接受前工作区 shapes 不变

#### Scenario: 缺提示且无默认类名则拒绝
- **WHEN** 选用开放词汇检测模型但请求未带 `prompt`，且数据集无可用类别名可拼默认提示
- **THEN** 请求失败并提示需填写检测提示词，不写入建议

#### Scenario: 闭集模型不强制 prompt
- **WHEN** 用户选用已启用的 YOLO/RT-DETR 等闭集检测模型且未传 `prompt`
- **THEN** 本图建议仍按既有 conf/iou 路径执行

### Requirement: 标注台露出开放词汇提示入口
可编辑标注台在当前选用的检测模型为开放词汇类型时，MUST 在本图建议区域展示可见的提示词输入（非仅悬停才发现）；MUST 提供用当前项目/数据集类别名填充默认提示的入口或自动预填。只读版本快照 MUST 禁用该入口（与既有 AI 入口限制一致）。

#### Scenario: 选中 Grounding 模型可见提示框
- **WHEN** 用户在可编辑标注台将检测模型切换为已启用的 GroundingDINO 项
- **THEN** 本图建议区可见提示词输入控件，可编辑后再点本图建议

#### Scenario: 切回闭集模型可隐藏强制提示
- **WHEN** 用户改选闭集检测模型
- **THEN** 不再要求填写开放词汇提示即可本图建议（提示框可隐藏或变为可选）

# Spec Delta

## MODIFIED Requirements

### Requirement: 建议层与工作区分离
系统 SHALL 将 AI 产出存为「建议」，在用户显式接受前 MUST NOT 写入该成员工作区 `shapes`，也 MUST NOT 仅因产生建议而改写 `draft`/`in_review`/`ready`。拒绝建议 MUST 丢弃对应建议项且不改工作区。接受建议 MUST 将几何写入工作区 shapes（类型须属于数据集 `enabled_annotation_types`），并可用当前选中或映射得到的 `classId`。接受写入的每条几何 MUST 由服务端标为 `origin=assist`，并写入该次建议所用模型 id 与显示名快照；MUST 更新该成员工作标注的标注时间（及按审核模式应写的通过时间）。

#### Scenario: 建议未采纳不进工作区
- **WHEN** 本图建议或点选返回若干检测/分割结果
- **THEN** 画布可以建议形态展示，但 GET 工作区标注 shapes 不含这些未接受项

#### Scenario: 接受写入可编辑标注
- **WHEN** 用户接受一条建议且数据集启用对应几何类型
- **THEN** 该条成为工作区 shapes 中的普通几何，可继续拖改/删/改类，且 `origin` 为 `assist` 并带模型快照

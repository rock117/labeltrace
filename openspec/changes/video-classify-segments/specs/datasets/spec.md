## ADDED Requirements

### Requirement: 分类数据集的视频分类入口
当数据集启用的标注类型包含 `classification` 时，产品 UI SHALL 提供进入「视频分类」工作台的入口（与普通 image/frame 标注台可区分）。未启用 `classification` 时 MUST NOT 提供该入口，或进入时拒绝并说明原因。

#### Scenario: 启用 classification 后可见入口
- **WHEN** 数据集已勾选整图分类，用户打开数据集详情
- **THEN** 可见进入视频分类工作台的入口

# Spec Delta

## MODIFIED Requirements

### Requirement: 导入素材默认不在素材库展示
由导入创建的素材 SHALL 标记为非素材库可见（`library_visible = false`）；素材库默认浏览 MUST NOT 列出这些素材，但数据集成员列表与标注台 MUST 可访问其内容。

#### Scenario: 素材库默认看不到导入图
- **WHEN** 导入完成后用户打开素材库某普通节点列表
- **THEN** 列表中不出现本次导入产生的、仍为非库可见的素材

#### Scenario: 数据集内可见导入图
- **WHEN** 用户打开刚导入的数据集成员列表
- **THEN** 可以看到导入的图像并可打开标注

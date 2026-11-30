# Spec Delta

## MODIFIED Requirements

### Requirement: 素材侧回溯
系统 SHALL 能根据素材返回来源类型（如 upload / import）、素材库路径（若有）、已挂标签、所属数据集列表，以及包含该素材的已发布版本列表；若来自导入，SHALL 关联到对应导入记录。

#### Scenario: 查看素材血缘
- **WHEN** 用户查询某素材的回溯信息
- **THEN** 响应包含来源类型、素材库路径（可空）、标签、引用该素材的数据集，以及包含该素材的版本标识

#### Scenario: 导入素材的来源
- **WHEN** 用户查询由数据集导入产生的素材的回溯信息
- **THEN** 来源类型为 import，并可定位到相关导入记录

#### Scenario: 帧追溯到源视频
- **WHEN** 用户查询 `media_kind=frame` 的素材回溯信息
- **THEN** 响应包含源视频标识以及帧序号（或等价时间位置）

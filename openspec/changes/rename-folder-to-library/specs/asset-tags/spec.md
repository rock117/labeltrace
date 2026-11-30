# Spec Delta

## MODIFIED Requirements

### Requirement: 素材挂载与摘除标签
系统 SHALL 允许给素材挂多个标签、摘除标签，且不得影响素材二进制或所在素材库。

#### Scenario: 挂多个标签
- **WHEN** 用户给素材挂上 `夜班` 与 `产线A`
- **THEN** 两个标签均与该素材关联

#### Scenario: 摘除标签
- **WHEN** 用户从素材上移除标签 `夜班`
- **THEN** 该素材不再匹配要求该标签的筛选

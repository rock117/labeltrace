# Spec Delta

## Purpose

为平台超管提供跨项目素材检索与生命周期操作（软删、恢复、硬删），避免只能在通用表工具里盲操作。

## ADDED Requirements

### Requirement: 超管素材检索
系统 SHALL 向平台超管提供分页素材检索。MUST 支持至少：文件名关键字、`media_kind`（image|video|frame）、软删状态；宜支持主归属 `library_id` / 项目过滤。结果 MUST 含素材 id、文件名、media_kind、主归属信息（有则）、软删状态；列表 MUST 分页（limit/offset/total）。

#### Scenario: 按文件名与类型检索
- **WHEN** 超管以文件名关键字与 `media_kind=image` 检索且存在匹配未删素材
- **THEN** 返回匹配分页项与 total

#### Scenario: 非超管不可检索全站素材
- **WHEN** 非平台超管调用超管素材检索接口
- **THEN** 请求失败（403）

### Requirement: 素材软删与恢复
平台超管 MUST 能对素材执行软删除与恢复。软删后前台库/检索 MUST 不再展示该素材（与现网软删过滤一致）。

#### Scenario: 软删后前台不可见
- **WHEN** 超管软删除素材 A
- **THEN** 普通成员列表/库浏览不再返回 A；超管检索在「已软删」筛选下仍可见 A

#### Scenario: 恢复后前台可见
- **WHEN** 超管恢复已软删素材 A
- **THEN** 满足归属与权限的前台列表可再次返回 A

### Requirement: 素材硬删受引用约束
平台超管 MUST 能请求硬删素材。若仍存在未解除的引用（与现网 admin 硬删规则一致，如数据集成员或版本快照引用），MUST 拒绝硬删并保持数据与对象存储不变；无阻塞引用时 MUST 删除行并尽力删除 Blob。

#### Scenario: 有数据集成员时拒绝硬删
- **WHEN** 素材仍被未删数据集成员引用且超管请求硬删
- **THEN** 请求失败，素材行与对象文件仍在

#### Scenario: 无引用时硬删成功
- **WHEN** 素材无阻塞引用且超管确认硬删
- **THEN** 数据库行删除，对象存储按既有尽力删除策略处理

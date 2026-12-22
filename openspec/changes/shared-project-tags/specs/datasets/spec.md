# Spec Delta

## ADDED Requirements

### Requirement: 数据集挂载项目标签
系统 SHALL 允许给数据集挂多个本项目未删除标签、摘除标签，且不得改写数据集成员、标注或已发版本。覆盖式写入 MUST 使用与素材相同的项目词表 `tagIds`。有写权限的成员 MUST 能在产品 UI 覆盖式编辑该数据集标签；只读成员 MUST 能看到芯片但 MUST NOT 看到写入口。数据集列表与详情 MUST 返回该数据集当前未删除标签（至少 `id` 与 `name`）。

#### Scenario: 给数据集挂标签
- **WHEN** 有写权限的用户给数据集 A 挂上 `夜班` 与 `产线A`
- **THEN** 详情与列表均显示这两个标签芯片

#### Scenario: 覆盖写入替换数据集标签
- **WHEN** 数据集 A 已挂 `夜班`，用户覆盖提交仅含 `产线A` 的标签集合
- **THEN** A 不再显示 `夜班`，只显示 `产线A`

#### Scenario: 只读成员不能改数据集标签
- **WHEN** 只读成员打开数据集详情
- **THEN** 可见已挂标签，界面不提供编辑标签入口

### Requirement: 按标签筛选数据集列表
系统 SHALL 支持按一个或多个标签筛选项目数据集列表；多标签取并集（命中任一即可），且 MUST 只查询数据集挂载，MUST NOT 因素材挂了同一标签而命中未挂该标签的数据集。筛选条件 MUST 可反映在可分享 URL（`/p/:projectId/datasets` 的 query）；打开带该 query 的地址 MUST 按 URL 筛选，不得依赖 localStorage。无匹配时 MUST 给出与「项目尚无数据集」可区分的空态。

#### Scenario: 多标签并集筛选数据集
- **WHEN** 用户用标签 `夜班` 与 `产线A` 筛选数据集列表
- **THEN** 只列出挂有其中任一标签的未删除数据集

#### Scenario: 拷贝筛选 URL 复现
- **WHEN** 已登录用户打开带标签筛选 query 的 `/p/:projectId/datasets?...`
- **THEN** 列表按该标签条件展示，与发出该链接时一致

#### Scenario: 筛空与尚无数据集可区分
- **WHEN** 项目有数据集但当前标签筛选无匹配
- **THEN** 界面给出「无匹配」类空态，而不是「还没有数据集」

# Spec Delta

## ADDED Requirements

### Requirement: 发版冻结标注来源与时间
发版快照中每名成员的工作标注 MUST 冻结当时各几何的 `id`、`origin` 与模型快照，以及该成员的 `annotated_at` / `approved_at` / `rejected_at`（及对应操作人）。只读浏览版本 MUST 展示这些冻结值。将版本应用到工作区时 MUST 把快照中的来源与三个时间写回工作区；MUST NOT 改写该版本快照。缺字段的旧快照 MUST NOT 用成员「曾接受」或 `updated_at` 补全。

#### Scenario: 发版后只读可见来源与时间
- **GIVEN** 工作区某成员含自动标注几何且已通过审核
- **WHEN** 用户发版并按该版本只读打开该图
- **THEN** 仍显示自动标注及当时模型名，以及发版时的标注时间与通过时间

#### Scenario: 应用到工作区恢复来源
- **GIVEN** 版本快照中素材 X 的几何为 `assist`
- **WHEN** 用户将该版本应用到工作区
- **THEN** 工作区 X 的对应几何仍为 `assist` 与快照中的模型名；版本快照不变

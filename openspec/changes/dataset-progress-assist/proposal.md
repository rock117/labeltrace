# Proposal

## Why

数据集负责人与标手需要一眼看到：成员标注漏斗（未标/草稿/待审/就绪/无目标）、图片来源、以及 AI 辅助进度（当前有待处理建议 / 曾接受过建议）。现有成员列表仅有来源与分配人筛选，概况缺少统一漏斗与 AI 两档；「曾接受」无显式字段。

## What Changes

- `dataset_assets` 增加显式「曾接受 AI」标记（接受建议时写入）
- 成员列表扩展：返回 `has_assist_suggestion`、`assist_accepted`；支持按 AI 档与标注状态筛选；`status_counts` 扩展含无目标与 AI 计数
- 数据集详情「概况」展示标注漏斗 + AI 计数，数字可跳进「图片」带筛选；「图片」页筛选与角标对齐
- 项目成员均可查看（不按角色分两套 UI）；`in_review` / 待审筛选项在 `review_mode=on` 时展示

## Capabilities

### New Capabilities

- `dataset-progress`: 数据集工作区成员进度与 AI 辅助档位的聚合、筛选与展示契约

### Modified Capabilities

- （无主库 specs；与 annotation / ai-assist 行为衔接在本 change delta）

## Impact

- `dataset_assets` 迁移；`accept` 建议路径；`GET …/datasets/{id}/assets`；DatasetsPage 概况/图片；可选标注台胶片角标复用字段

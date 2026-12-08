# Spec Delta

## Purpose

让项目成员在数据集工作区看到标注进度漏斗、来源与 AI 辅助两档（有待处理建议 / 曾接受），并能按同一维度筛选成员列表。

## ADDED Requirements

### Requirement: 曾接受 AI 须有显式字段
当用户接受该成员上至少一条 AI 建议时，系统 MUST 在对应 `dataset_assets` 写入不可空的「曾接受」时间戳（若已有则保留首次或更新为最近一次均可，但 MUST 保持非空）。拒绝建议 MUST NOT 清除该标记。未接受过则字段为空。

#### Scenario: 接受后标记曾接受
- **WHEN** 用户接受某成员的一条或多条 AI 建议
- **THEN** 该成员 `assist_accepted` 为真，后续列表与计数可见

### Requirement: 成员列表暴露 AI 与无目标
`GET` 数据集成员分页 MUST 对每条返回：`has_assist_suggestion`（当前有未处理建议）、`assist_accepted`（曾接受）。响应计数 MUST 含：全部、未标注、草稿、待审、就绪、就绪无框（无目标）、有建议、曾接受。系统 MUST 支持按 `ann_status`（含 `ready_empty`）与 AI 档（有建议 / 曾接受）筛选；筛选与分页 MUST 在服务端完成。

#### Scenario: 按有建议筛选
- **WHEN** 用户筛选「有 AI 建议」
- **THEN** 仅返回当前仍有未处理建议的成员，且 total 与筛选一致

#### Scenario: 概况计数与列表一致
- **WHEN** 用户打开成员列表（默认筛选）
- **THEN** 返回的 status/AI 计数与当前权限可见成员集合一致（annotator 仅见自己的时，计数也仅自己的）

### Requirement: 数据集 UI 展示漏斗并可跳转筛选
数据集详情 SHALL 在概况展示标注漏斗与 AI 两档计数（待审仅在 `review_mode=on` 时强调展示）。项目成员均可查看。点击计数 MUST 进入图片页并套用对应筛选。图片网格/列表 MUST 能区分状态与 AI 两档（角标或等价）。

#### Scenario: 点「有建议」进图片筛选
- **WHEN** 用户在概况点击有建议计数
- **THEN** 打开图片页且列表仅为有建议成员

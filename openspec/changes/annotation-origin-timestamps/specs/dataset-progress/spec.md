# Spec Delta

## MODIFIED Requirements

### Requirement: 曾接受 AI 须有显式字段
当用户接受该成员上至少一条自动标注时，系统 MUST 把写入工作区的对应几何标为 `origin=assist` 并保存当时模型快照。列表、计数与来源展示 MUST 以当前工作区几何是否仍含 `assist` 为准。拒绝建议 MUST NOT 改写已有工作区几何来源。成员级「曾接受」时间戳 MUST NOT 再作为产品来源或筛选依据。

#### Scenario: 接受后标记曾接受
- **WHEN** 用户接受某成员的一条或多条 AI 建议
- **THEN** 该成员当前工作区含 `assist` 几何，后续列表与计数可见「含自动标注」

### Requirement: 成员列表暴露 AI 与无目标
`GET` 数据集成员分页 MUST 对每条返回：`has_assist_suggestion`（当前有未处理建议）、`has_assist_shapes`（当前工作区几何含 `assist`）。响应计数 MUST 含：全部、未标注、待审、驳回待改、就绪、就绪无框（无目标）、有建议、含自动标注。系统 MUST 支持按 `ann_status`（含 `ready_empty`）与 AI 档（有建议 / 含自动标注）筛选；筛选与分页 MUST 在服务端完成。MUST NOT 再返回或按 `assist_accepted` 筛选。

#### Scenario: 按有建议筛选
- **WHEN** 用户筛选「有 AI 建议」
- **THEN** 仅返回当前仍有未处理建议的成员，且 total 与筛选一致

#### Scenario: 概况计数与列表一致
- **WHEN** 用户打开成员列表（默认筛选）
- **THEN** 返回的 status/AI 计数与当前权限可见成员集合一致（annotator 仅见自己的时，计数也仅自己的）

#### Scenario: 按含自动标注筛选
- **WHEN** 用户筛选「含自动标注」
- **THEN** 仅返回当前工作区仍有 `origin=assist` 几何的成员

### Requirement: 数据集 UI 展示漏斗并可跳转筛选
数据集详情 SHALL 在概况展示标注漏斗与 AI 两档计数（待审仅在 `review_mode=on` 时强调展示）。项目成员均可查看。点击计数 MUST 进入图片页并套用对应筛选。图片网格/列表 MUST 能区分状态与 AI 两档（角标或等价）。AI 第二档产品文案 MUST 为「含自动标注」，MUST NOT 再展示「曾接受」。

#### Scenario: 点「有建议」进图片筛选
- **WHEN** 用户在概况点击有建议计数
- **THEN** 打开图片页且列表仅为有建议成员

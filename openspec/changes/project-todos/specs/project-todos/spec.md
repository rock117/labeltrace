# Spec Delta：project-todos

## Purpose

为项目成员提供按角色聚合的、可跳转的人工工作队列（待办），与后台 Job 任务中心分离。

## ADDED Requirements

### Requirement: 待办派生列表
系统 MUST 提供 `GET /v1/projects/{project_id}/todos`，对登录项目成员返回分页 `{ items, total, limit, offset }`。条目 MUST 由现有领域数据**派生**（不得为 P0 三类落独立待办表）。每条 MUST 含：`kind`、`summary`（短中文）、`count`、`dataset_id`（若适用）、`dataset_name`、`href`（项目内相对路径，含 query，供前端拼 `/p/:projectId/...`）、`arrived_at`（该聚合进入当前待办态的**最近**时间，可空）。`arrived_at` 依据显式字段：`reject_mine`→`rejected_at`；`review`→待审标注的 `updated_at`；`annotate_mine`→未驳回草稿的 `created_at`；纯无标注记录且无其它时间字段时 MUST 为 null（禁止用路径/素材创建时间猜测）。非成员 MUST 403。仅 `viewer` 角色 MUST 得到空列表（total=0），不得报错伪装有工作。

P0 `kind` 枚举：

| kind | 谁可见 | 计数依据 |
|------|--------|----------|
| `annotate_mine` | 有写权限 | 本集 `assignee=当前用户`，且无工作标注，或 `status=draft` 且 `rejected_at` 为空 |
| `reject_mine` | 有写权限 | 本集 `assignee=当前用户`，`status=draft` 且 `rejected_at` 非空 |
| `review` | 项目 owner | 数据集 `review_mode=on`，工作标注 `status=in_review` 的成员数 |

同一 `(kind, dataset_id)` 聚合成一条；`count` 为该聚合数量；`count=0` MUST NOT 出现在列表。可选 query `kind` 过滤；默认 limit 约 40–60，`le`≤200。

#### Scenario: 标注员看到待我标注
- **GIVEN** 数据集成员分给甲且尚无标注或为未驳回草稿
- **WHEN** 甲请求本项目待办
- **THEN** 含 `kind=annotate_mine`，summary 可读，`count`≥1，`href` 指向标注台且含该 `dataset` 与 `scope=mine` 及待处理筛选

#### Scenario: 负责人看到待审
- **GIVEN** 审核开启且存在 `in_review` 标注
- **WHEN** owner 请求待办
- **THEN** 含 `kind=review`，`href` 指向标注台该集并筛待审

#### Scenario: 驳回待改与普通草稿分开
- **GIVEN** 甲的某图被驳回（`draft` 且 `rejected_at` 非空）
- **WHEN** 甲请求待办
- **THEN** 该图计入 `reject_mine`，MUST NOT 再计入同集的 `annotate_mine`

#### Scenario: viewer 空列表
- **WHEN** 仅 viewer 角色请求待办
- **THEN** `items=[]` 且 `total=0`

#### Scenario: 非成员拒绝
- **WHEN** 非成员请求待办
- **THEN** 403

### Requirement: 待办 UI 与深链
工作区 MUST 在侧栏「当前项目」下、业务分组之上提供「待办」入口，路由 `/p/:projectId/todos`（可分享）。页面 MUST 以**表格**分页列出与我相关的待办，表头至少含：类型、数据集、说明、数量、到达时间、操作；空态说明无待办并引导去数据集/标注台。单击整行（或「打开」）MUST 导航到条目 `href` 对应标注台（带 project 前缀），MUST NOT 在待办页内嵌标注编辑。页面文案 MUST 标明不含后台抽帧/导入任务。侧栏「待办」文案旁 MUST 在存在与我相关待办时显示红色数量角标（取列表 `total`；无待办不显示）。

#### Scenario: 打开待办页
- **WHEN** 已选项目的写权限成员打开侧栏「待办」
- **THEN** 可见带表头的待办表格（含到达时间列）；点「待我标注」行进入标注台且胶片为分给我的待处理队列

#### Scenario: 驳回待办有到达时间
- **GIVEN** 甲有驳回待改
- **WHEN** 甲打开待办列表
- **THEN** 该行 `arrived_at` 为对应 `rejected_at`（聚合取最近）

#### Scenario: 侧栏角标
- **GIVEN** 当前用户有至少一条派生待办
- **WHEN** 打开已选项目的工作区
- **THEN** 侧栏「待办」旁显示红色数字（等于待办条数）；无待办时不显示角标

#### Scenario: 与后台任务分离
- **WHEN** 用户查看侧栏
- **THEN** 「待办」在业务组之上；「后台任务」仍在侧栏脚

## MODIFIED Requirements

### Requirement: 驳回标记（annotation）
owner 将 `in_review` **驳回**为 `draft` 时，系统 MUST 写入 `annotations.rejected_at`（时间戳）。标注员再次交审/提交为 `in_review` 或 `ready`、或 owner **通过**时，MUST 清空 `rejected_at`。仅存草稿（保持 `draft`）MUST NOT 清空。`rejected_at` 用于待办与成员筛选 `ann_status=rejected`；不是独立 status 枚举值。

#### Scenario: 驳回写入标记
- **WHEN** owner 驳回待审标注
- **THEN** `status=draft` 且 `rejected_at` 非空

#### Scenario: 再交审清除标记
- **WHEN** 被驳回的标注交审为 `in_review`
- **THEN** `rejected_at` 为空

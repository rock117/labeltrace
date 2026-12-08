# Spec Delta：user-notifications

## Purpose

账号级消息中心：后台任务等事件完成后投递给相关用户，顶栏展示未读并支持已读。

## ADDED Requirements

### Requirement: 任务终态通知
当带 `created_by` 的 job 进入 succeeded / failed / cancelled 时，系统 MUST 向该用户写入一条通知（含 kind、标题、摘要、job/project 引用）。无 `created_by` MUST NOT 猜测接收人。

#### Scenario: 任务成功通知发起人
- **WHEN** 用户发起的 job 变为 succeeded
- **THEN** 该用户有一条未读通知，ref 含 job_id

### Requirement: 未读与列表
登录用户 MUST 能查询未读数量与分页通知列表；可筛仅未读。

#### Scenario: 角标未读数
- **WHEN** 用户有 3 条未读
- **THEN** unread-count 返回 3

### Requirement: 已读
用户 MUST 能将单条或全部未读标为已读；已读后未读数相应减少。

#### Scenario: 单条已读
- **WHEN** 用户对某未读通知执行已读
- **THEN** 该条 read_at 非空且不再计入未读

### Requirement: 工作区铃铛 UI
工作区顶栏 MUST 显示铃铛与未读角标；展开可见消息列表与已读操作。

#### Scenario: 打开铃铛
- **WHEN** 用户点击铃铛
- **THEN** 可见最近通知列表

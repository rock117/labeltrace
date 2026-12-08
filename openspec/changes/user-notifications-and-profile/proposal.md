## Why

后台任务完成后，用户若不在任务页或标注台，无法感知结果。需要账号级消息中心（铃铛 + 未读数）。同时右上角仅有用户名/退出，缺少账户资料与改密入口。

## What Changes

- 新表 `notifications`：按用户投递；job 终态写入；未读角标与已读。
- 工作区顶栏铃铛：未读数、下拉列表、标已读。
- 薄账户页：基本资料、改密码、我参与的项目；入口在用户菜单。

## Capabilities

### New Capabilities

- `user-notifications`: 账号级通知写入、列表、未读与已读
- `user-account-profile`: 账户资料页与改密

### Modified Capabilities

- （无强制改既有 capability 文件名；job 终态钩子在 design 约定）

## Impact

- 后端：`notifications` 模型 + 迁移；`/v1/me/notifications*`；`/v1/me` 扩展或账户 API；改密；job 收尾写通知
- 前端：AppShell 铃铛；`/account` 页；用户菜单
- 文档：指南补一句

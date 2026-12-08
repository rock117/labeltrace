# Spec Delta：user-account-profile

## Purpose

为登录用户提供薄账户页：查看基本资料、修改密码、浏览自己参与的项目。

## ADDED Requirements

### Requirement: 账户资料
登录用户 MUST 能查看自己的 username、注册时间、是否平台超管；MUST NOT 在此页暴露 password_hash。

#### Scenario: 打开账户页
- **WHEN** 用户从菜单进入个人资料
- **THEN** 可见基本资料只读字段

### Requirement: 修改密码
用户 MUST 能用当前密码验证后设置新密码；当前密码错误 MUST 拒绝。

#### Scenario: 改密成功
- **WHEN** 用户提交正确当前密码与合规新密码
- **THEN** 之后须用新密码登录

### Requirement: 我的项目
账户页 MUST 列出当前用户作为成员的项目及角色摘要。

#### Scenario: 列出参与项目
- **WHEN** 用户打开账户页且加入了多个项目
- **THEN** 可见项目名称与角色列表

### Requirement: 入口
工作区用户菜单 MUST 提供进入账户页的入口。

#### Scenario: 菜单进账户
- **WHEN** 已登录用户打开用户菜单
- **THEN** 可见「个人资料」或等价入口

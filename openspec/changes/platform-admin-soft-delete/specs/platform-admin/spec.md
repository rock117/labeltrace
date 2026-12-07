# Spec Delta

## Purpose

平台超管使用单独后台管理每一张表的行：可以软删除、恢复软删除，也可以物理删除。项目里的负责人没有物理删除权限。

## ADDED Requirements

### Requirement: 平台超管与项目角色分离
用户 MUST 用独立于项目成员角色的 `is_platform_admin` 表示平台超管。项目成员页 MUST NOT 授予或取消该标识。配置中的超管用户名在服务启动时 MUST 把对应用户标为超管，且 MUST NOT 因为名单里没有某人就自动取消其超管。

#### Scenario: 负责人不是超管
- **WHEN** 一个项目负责人没有 `is_platform_admin`，并调用物理删除接口
- **THEN** 系统返回 403，该行保持原样

#### Scenario: 启动时提升名单中的用户
- **WHEN** 服务启动，配置的超管用户名对应已注册用户
- **THEN** 该用户 `is_platform_admin` 为真

### Requirement: 后台可软删、恢复与硬删
仅平台超管 MUST 能打开后台，并对每一张表的行执行软删除、恢复或物理删除。后台接口路径 MUST 以 `/api/v1/admin` 开头。后台列表 MUST 分页，并 MUST 能分别查看 `is_deleted = 0` 与 `is_deleted = 1` 的行。非超管 MUST 看不到后台入口，调用后台接口 MUST 返回 403。前台 MUST NOT 提供恢复或物理删除。

#### Scenario: 超管软删除一条仍在前台的行
- **WHEN** 超管在后台对一条 `is_deleted = 0` 的行执行软删除
- **THEN** 该行变为 `1`，前台列表不再返回它

#### Scenario: 超管恢复
- **WHEN** 超管在后台恢复一条 `is_deleted = 1` 的行，且名称未被未删除行占用
- **THEN** 该行变为 `0`，前台再次返回它

#### Scenario: 非超管进不了后台
- **WHEN** 项目负责人打开应用
- **THEN** 看不到后台入口，直接请求后台地址或接口得到 403

### Requirement: 物理删除不级联
物理删除 MUST 只删除超管点名的那一行。若仍有其他行通过外键引用它，MUST 拒绝并保持该行与引用行不变。系统 MUST NOT 用数据库 `ON DELETE CASCADE` 在物理删除时清掉子行。物理删除素材或模型文件时 MUST 删除对应 BlobStore 对象，MUST NOT 删除服务器入库的源文件。

#### Scenario: 仍有子行时拒绝硬删
- **WHEN** 超管物理删除一条仍被其他行引用的记录
- **THEN** 系统拒绝，该行与引用它的行都还在

#### Scenario: 硬删未引用素材
- **WHEN** 超管物理删除一条已无引用的素材
- **THEN** 该行从数据库消失，其 BlobStore 对象被删除；若它来自服务器入库，源文件仍在

### Requirement: 注册审核开关
系统 MUST 提供平台级开关「注册是否需要审核」，默认关闭。仅平台超管 MUST 能读取和修改该开关，接口在 `/api/v1/admin/settings`。关闭时新注册账号为 `approved`，并签发登录会话。打开时新注册账号为 `pending`，MUST NOT 签发会话。开关只影响之后的注册；已经 `approved` 的账号 MUST 保持可用。开发用 `X-User-Id` 自动建号 MUST 直接为 `approved`。

#### Scenario: 关闭审核时注册即可用
- **WHEN** 开关关闭，用户注册
- **THEN** 账号为 `approved`，并得到登录令牌

#### Scenario: 打开审核时注册不能登录
- **WHEN** 开关打开，用户注册后用该密码登录
- **THEN** 账号为 `pending`，注册响应没有令牌，登录被拒绝

### Requirement: 超管审核用户
后台 MUST 提供分页的用户列表，可按 `pending`、`approved`、`rejected` 筛选。仅平台超管 MUST 能通过或拒绝账号。`pending` 与 `rejected` 的账号 MUST NOT 登录，也 MUST NOT 调用其它需登录接口。通过后该账号可以登录。超管 MUST NOT 拒绝自己或另一名平台超管。邀请成员时的用户搜索 MUST 只返回 `approved` 账号。

#### Scenario: 通过后可以登录
- **WHEN** 超管通过一名 `pending` 用户
- **THEN** 该用户可以登录

#### Scenario: 拒绝后不能使用
- **WHEN** 超管拒绝一名已通过的普通用户
- **THEN** 该用户再登录被拒绝

#### Scenario: 不能拒绝超管自己
- **WHEN** 超管拒绝自己的账号
- **THEN** 系统返回 409，该账号仍为 `approved`

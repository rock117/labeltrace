# Spec Delta

## Purpose

为标注台 AI 辅助提供平台级、可后台配置的模型目录，并让有标注写权限的用户在建议/点选/批量时从已启用列表中选型，权重路径由运维在目录中声明而非改代码。

## ADDED Requirements

### Requirement: 平台辅助模型目录
系统 SHALL 持久化平台级辅助模型目录。每条记录至少含：稳定 `id`（或 UUID）、展示名、`kind`（`detect` | `segment`）、权重定位（绝对路径或相对 `ASSIST_WEIGHTS_DIR` 的文件名，可选下载 URL）、是否启用、是否该 kind 的默认项、排序。同一 `kind` 同时至多一个默认项。目录与项目 `ml_models` 分离。

#### Scenario: 超管新增检测模型
- **WHEN** 平台超管创建一条 `kind=detect`、启用、指向可读权重文件的目录项并设为默认
- **THEN** 目录持久化成功；该 kind 上原默认项（若有）不再为默认

#### Scenario: 停用模型不可再选
- **WHEN** 超管将某模型设为未启用
- **THEN** 标注台可选列表不再包含该项；若其曾为默认，该 kind MUST 另有启用默认或回退环境配置

### Requirement: 后台维护权限
辅助模型目录的创建、更新、删除、启用/默认切换 MUST 仅平台超管可调用。非超管 MUST 收到拒绝（403）。

#### Scenario: 非超管写目录
- **WHEN** 非平台超管调用写目录接口
- **THEN** 请求失败且目录不变

### Requirement: 标注台可读启用列表
对项目有权使用 AI 辅助的用户（与 suggest 写权限一致），系统 SHALL 提供只读列表：仅返回后台目录中**已启用**且来源为手动登记（`upload` / `ml_model` / `preset`）的模型，可按 `kind` 过滤，含展示名、是否默认、`id`。MUST NOT 把运维 ENV 权重混入可选列表；MUST NOT 向非超管暴露未启用项的管理字段以外的敏感运维细节（如内部绝对路径可对标注端省略或脱敏）。

#### Scenario: 按 kind 拉检测列表
- **WHEN** 标注台请求 `kind=detect` 的启用模型列表且后台目录中有至少一条启用检测模型
- **THEN** 返回这些项；其中恰好一条（或零条）标记为默认；不含未在后台登记的环境权重

#### Scenario: 目录为空时明确报错
- **WHEN** 某 `kind` 无任何启用目录项（或无默认项且请求未带 modelId）
- **THEN** 列表可为空；推理 MUST 返回可读错误，提示到后台「模型管理」添加并启用；MUST NOT 回退 `ASSIST_*` 环境权重

### Requirement: 建议请求携带 modelId
本图建议、智能点选、批量预标 MUST 接受可选 `modelId`。若提供，MUST 解析为目录中**已启用**且 `kind` 匹配的项并加载其权重；若未提供，MUST 使用该 kind 的默认目录项。目录无可用项时 MUST 返回可读错误且不写入建议。无效或未启用的 `modelId` MUST 返回可读错误且不写入建议。`ASSIST_*` MUST NOT 作为运行时第二条加载路径。

#### Scenario: 选用指定检测模型做本图建议
- **WHEN** 用户选择某启用检测模型并点本图建议
- **THEN** 推理使用该条目权重；建议记录可保留所用模型标识便于排查

#### Scenario: modelId 未启用
- **WHEN** 请求携带未启用或不存在的 `modelId`
- **THEN** API 失败，不产生建议行

### Requirement: 标注台选型 UI
可编辑标注台 SHALL 在本图建议 / 批量预标提供检测模型选择；在智能点选提供分割模型选择（该 kind 启用列表非空时）。无启用项时 MUST 显示回退说明或禁用入口并提示配置，禁止静默假成功。

#### Scenario: 建议 Tab 切换检测模型
- **WHEN** 检测启用列表有多项且用户切换下拉后再点本图建议
- **THEN** 使用新选模型推理

#### Scenario: 无分割模型可点选
- **WHEN** `kind=segment` 启用列表为空
- **THEN** 智能点选不可用或点击后得到可读错误，不写入空建议冒充成功；MUST NOT 依赖 `ASSIST_*` 静默继续

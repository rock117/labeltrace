## ADDED Requirements

### Requirement: 推理按 Provider 集成身份可插拔
系统 SHALL 通过 `AssistInferenceProvider` 执行辅助推理（至少：本图检测建议、点选分割建议）。每条 `assist_models` MUST 绑定 `provider`（集成身份，默认 `local`），可选 `provider_options`（JSON）。多种 Provider MUST 可并存；标注台选用模型即选用其 Provider。全局/ENV 默认 Provider MUST 仅作未填字段的兜底，MUST NOT 强制全站唯一后端。领域层 MUST NOT 以传输名（如「http」）作为唯一产品级 Provider 名；HTTP JSON 可为可复用驱动。

#### Scenario: 本地模型默认走 local
- **WHEN** 目录中某检测模型 `provider` 为 `local`（或未迁移前的默认）
- **THEN** 本图建议仍由服务器本地权重推理，建议写入 `assist_suggestions` 且须显式采纳

#### Scenario: 按模型选择 Provider 而非全局锁死
- **GIVEN** 目录中同时存在 `provider=local` 与 `provider=<remote_id>` 的启用检测模型
- **WHEN** 用户分别选择二者发起本图建议
- **THEN** 系统分别调用对应 Provider；不得因全局设置而忽略模型行上的 `provider`

#### Scenario: 未知 Provider 失败可读
- **WHEN** 模型行 `provider` 未注册且无法按驱动解析
- **THEN** 返回可读错误并记日志，MUST NOT 静默空成功

### Requirement: HTTP JSON 远程驱动契约
当某模型经 HTTP JSON 驱动调用远程推理时，系统 SHALL 按公开接口文档发送图像与参数，并将响应归一为与本地一致的建议几何（绝对像素）。远程错误（超时、非 2xx、非法坐标）MUST 映射为可读失败并记日志。密钥 MUST 仅通过环境变量名引用，MUST NOT 写入建议正文或审计明文。

#### Scenario: 远程检测返回框
- **WHEN** 远程 `/v1/detect` 返回合法 `items`（rect bbox 为图像像素坐标）
- **THEN** 系统写入对应成员的 `assist_suggestions`，类别映射规则与本地建议相同（对不上词表则 classId 空 + labelHint）

#### Scenario: 远程失败不冒充无目标
- **WHEN** 远程超时或返回 5xx
- **THEN** 本图建议请求失败；MUST NOT 将工作区标注标为 ready 空框

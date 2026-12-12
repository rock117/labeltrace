## MODIFIED Requirements

### Requirement: 训练执行可插拔（Provider）
系统 SHALL 通过 `TrainProvider`（历史名 TrainExecutor）执行训练。创建 Training Run 时 MUST 冻结 **provider id**（存于字段 `executor`，语义为集成身份，默认 `mock`）。多种 Provider MUST 可并存配置；全局/ENV 默认仅作未指定时的兜底。Provider id MUST NOT 使用笼统的 `http` 或 `external`；远程经具名 id，可选 `config.provider_options.driver=http_json`。本阶段除 `mock` 外，其它 Provider MAY 仅定义接口并在调用时返回可读「尚未实现」。

#### Scenario: mock 训练仍可用
- **WHEN** 用户以 provider id `mock` 创建并执行训练 Run
- **THEN** 行为与既有 mock 训练一致（进度、假产物、成功后可登记模型）

#### Scenario: 未实现的 local 可读失败
- **WHEN** 用户指定 provider id `local` 且实现尚未落地
- **THEN** 系统拒绝执行或 Job 失败，错误可读说明尚未实现；MUST NOT 静默写成 succeeded

#### Scenario: 禁止笼统 http 作为 provider id
- **WHEN** 创建训练 Run 时指定 provider id 为 `http` 或 `external`
- **THEN** 校验失败并提示使用具名集成 id（及可选 http_json 驱动）

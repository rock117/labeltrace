## ADDED Requirements

### Requirement: 基于版本创建训练 Run
项目负责人 SHALL 能对已发数据集版本创建训练 Run：记录 `version_id`、执行器、配置快照（如 epochs/seed）、状态。创建时 MAY 覆盖默认执行器（`mock` | `local` | `external`）；未指定则用服务端默认。系统 SHALL 入队异步任务执行训练。非负责人 MUST 被拒绝。

#### Scenario: 创建 mock 训练
- **WHEN** 负责人对某版本创建训练且执行器为 mock（或默认 mock）
- **THEN** 出现 status 为 queued/running 的 Run，随后变为 succeeded 或 failed

### Requirement: 训练执行器可插拔
领域训练逻辑 MUST 仅依赖 TrainExecutor 抽象；P0 MUST 提供 `mock` 实现（假进度、假 metrics、假权重写入 BlobStore）。`local` / `external` MAY 未实现，选用时 MUST 返回明确错误而非静默成功。

#### Scenario: mock 成功产出
- **WHEN** mock 训练完成
- **THEN** Run 含 metrics，并有可下载的 weights 产物，且自动登记模型（见 project-models）

### Requirement: 训练 Run 列表与详情
系统 SHALL 提供项目级训练 Run 分页列表与按 id 详情（含 status、progress、metrics、error、关联 version/model）。产品 UI SHALL 能从版本上下文发起训练并查看状态。

#### Scenario: 查看训练详情
- **WHEN** 用户打开某 training run
- **THEN** 可见状态、所用版本、执行器与成功时的指标摘要

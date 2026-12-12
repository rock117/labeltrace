# Design: ML Train / Infer Provider

## Context

- 辅助推理：见 `assist-inference-provider` 与 [AI辅助推理Provider](../../../docs/guides/AI辅助推理Provider.md)
- 训练/推测：已有 Job `model_train` / `model_infer`、`ml_training` / `ml_inference` Facade、mock 执行器
- 用户文档：[训练与推测Provider](../../../docs/guides/训练与推测Provider.md)、[Train-Infer-HTTP-JSON接口](../../../docs/guides/Train-Infer-HTTP-JSON接口.md)

## Goals / Non-Goals

**Goals（本阶段）**

- Provider id = 集成身份（`mock`、`local`、`acme_train`…）；禁止用笼统 `http` / `external` 当唯一产品名
- HTTP JSON 为可复用 **driver**；多家远程各有 provider id
- 接口与注册表就绪；文档契约清晰
- 多种 Provider 可配置并存；Run 创建时冻结所选 provider id

**Non-Goals（本阶段）**

- 实现 `local` Ultralytics / 真实 GPU 训练
- 实现 HTTP JSON 客户端真实调用
- 重命名 DB 列 `executor` → `provider`（语义先改，列名可后续迁移）
- 多 Provider 结果融合

## Decisions

### D1. 与 Assist 对齐的分层

```text
API → ml_training / ml_inference（鉴权、组上下文、写 Run/产物、DB 短会话）
         ↓
   TrainProvider / InferProvider
         ├── mock（已实现）
         ├── local（接口占位）
         └── 具名远程 + http_json 驱动（接口占位）
```

### D2. 字段约定（无迁移）

| 位置 | 约定 |
|------|------|
| `training_runs.executor` / `inference_runs.executor` | 存 **provider id**（历史列名） |
| `config.provider_options` | 可选 JSON：`driver`、`base_url`、`api_key_env`、`timeout_s`、远程 job 路径等 |
| ENV 默认 | `TRAIN_EXECUTOR` / `INFER_EXECUTOR` → 默认 provider id（仍兼容，推荐值 `mock`） |

### D3. 同步 `run` vs 异步

- P0 Job handler 仍调用 `provider.run(ctx) → Result`（mock 同步短阻塞）
- 远程实现时：可在 Provider **内部** submit+poll，对外仍是 `run`；或后续加 `submit`/`poll` 而不改 Facade
- HTTP 契约以**异步训练 job** + **可同步或异步的推测** 文档化

### D4. 命名废弃

- 文档与新代码注释停止推荐 `external` 作为 provider id
- 若传入 `external`：校验拒绝并提示改为具名 id + `driver=http_json`
- `http` 作为 provider id MUST 拒绝

## Risks

| 风险 | 缓解 |
|------|------|
| 列名 executor 易误导 | 注释 + 指南写明「存 provider id」；后续迁移列名 |
| 占位被当成已支持 | `local`/远程 factory 明确抛「尚未实现」 |

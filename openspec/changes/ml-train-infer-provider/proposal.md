# Change: 训练 / 推测 Provider 抽象（接口先定）

## Why

AI 辅助已按「集成 Provider id + 可选 HTTP JSON 驱动」拆分。项目侧**训练**与**推测**目前虽有 `TrainExecutor` / `InferExecutor`，但产品语义仍是 `mock | local | external`，易与传输名混淆，也不便多家远程并存。需与辅助推理同一套命名与分层；本阶段**只定接口与文档**，不实现真实 local / 远程训练推测。

## What Changes

- 文档：训练/推测 Provider 总览 + Train/Infer HTTP JSON 契约（异步训练、批量推测）
- 代码：明确 `TrainProvider` / `InferProvider` 接口、注册表、`provider_id`；`mock` 仍为唯一可跑实现；`local` 与 HTTP JSON 驱动仅占位（调用即可读「尚未实现」）
- 约定：Run 上现有字段 `executor` **语义升级为冻结的 provider id**（暂不改列名）；`config.provider_options` 承载驱动配置
- Spec delta：`model-training` / `model-inference`

## Impact

- 与 `assist-inference-provider` 对齐的产品语言
- 后续接 Ultralytics 本机或外部训练/推理平台时只加注册，不改 Facade/Job 主路径
- Non-goal：本 change 不做真实训练/远程调用、不做 DB 列重命名迁移

# Change: AI 辅助推理 Provider 抽象

## Why

标注台 AI 辅助目前绑定服务器本地权重推理（ONNX / `.pt`）。后续要接多家外部推理服务，若继续在 `services/assist.py` 写死本地路径，每接一家就要改领域层。需要与 BlobStore / JobBackend 同级的**可插拔推理 Provider**：按模型绑定集成身份，多种并存；HTTP 仅为传输细节。

## What Changes

- 引入 `AssistInferenceProvider`（detect / segment-click 等）与 **provider id 注册表**（如 `local`、具名远程集成）。
- `assist_models` 增加 `provider` + `provider_options`；默认 `local`。
- 可复用 **HTTP JSON 驱动**（非产品名「Http Provider」）：文档约定请求/响应，多家具名 provider 可共用该驱动或各自适配器。
- 标注台 API / 建议采纳契约不变；领域层禁止依赖具体本地 Detector 类型分支（逐步迁入 Local Provider）。
- 用户文档：`docs/guides/AI辅助推理Provider.md`、`docs/guides/Assist-HTTP-JSON接口.md`。

## Impact

- Affected specs: `ai-assist`（delta）
- Affected code: `backend/app/assist/providers/*`、`assist_catalog`、`services/assist.py`、`assist_models` 迁移、管理端模型字段（可后置 UI）
- 非目标：多 Provider 结果融合；一键切换「全站唯一 Provider」锁死本地

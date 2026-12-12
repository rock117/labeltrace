# Design: Assist Inference Provider

## Context

现有栈：`assist_models` 目录 → `resolve_assist_weight` → `get_assist_detector` / `get_assist_segmentor` → 建议写入 `assist_suggestions`。本地已有 `AssistDetector` / `AssistSegmentor` 协议，但是**权重级**抽象，不是**服务集成级**抽象。

权威用户文档：

- [AI辅助推理Provider](../../../docs/guides/AI辅助推理Provider.md)
- [Assist-HTTP-JSON接口](../../../docs/guides/Assist-HTTP-JSON接口.md)

## Goals / Non-Goals

**Goals**

- Provider id = 集成身份（`local`、`acme_detect`…）；多种并存，按模型行绑定
- 全局仅「默认 provider / 新建兜底」，不锁死全站只用一家
- HTTP JSON 为可复用 **driver**；产品配置不暴露「Http Provider」作为唯一名
- 建议仍须显式采纳；慢推理不占 DB 会话

**Non-Goals**

- 同请求多 Provider 投票融合
- 移植全部云厂商 SDK
- 本 change 必做管理端完整远程模型表单（可 API/字段先就绪，UI 后补）

## Decisions

### D1. 分层

```text
API / Job → services.assist（鉴权、读图元数据、类别映射、upsert 建议）
                ↓
         AssistInferenceProvider.detect | segment_click | …
                ↓
    ┌───────────┼───────────┐
 local     http_json驱动   具名适配器…
```

- **Facade**（`services.assist`）：项目/数据集/素材、Blob 取图、class 映射、落库
- **Provider**：图 → `AssistProposal[]`（绝对像素几何 + labelHint/score）
- **Detector/Segmentor**：仅 Local Provider 内部实现细节

### D2. 配置挂在模型行

| 字段 | 说明 |
|------|------|
| `provider` | 集成 id，默认 `local` |
| `provider_options` | JSON：远程 `base_url`、`timeout_s`、`api_key_env`、远程 `model_id`、路径改写等 |
| `source` | 目录来源枚举：`upload` \| `ml_model` \| `preset` \| `remote`（远程项 MUST 为 `remote`；已废弃 `path`） |

解析：`resolve_assist_weight`（或后继 `resolve_assist_endpoint`）带回 provider 与 options；`get_inference_provider(provider_id, options, local_paths…)`。

### D3. HTTP JSON 驱动

- 内部类/模块名：`HttpJsonAssistProvider` / transport
- 注册：可用 provider id = 配置中的具名 id，**driver** = `http_json`
- 契约见 `docs/guides/Assist-HTTP-JSON接口.md`（detect / segment-click；同步；绝对像素）
- 密钥：只读 ENV 名（`api_key_env`），禁止写入 suggestions.detail / 审计明文

### D4. 与现有 isinstance 分支

P0：Local Provider **内部**暂可保留对 YOLO seg/obb/cls 的分支；Facade **不再**新增对具体 Detector 的 `isinstance`。后续再把任务类型收进 Local 子策略。

### D5. 默认与兼容

- 已有 `assist_models` 行：`provider=local`，行为与改前一致
- `ASSIST_DEFAULT_PROVIDER`（可选 ENV）仅影响「未填 provider」的兜底，默认 `local`

## Risks

| 风险 | 缓解 |
|------|------|
| 远程超时拖垮 worker | timeout + Job 内推理；短请求明确超时 |
| 坐标约定不一致 | 接口文档强制 imageWidth/Height + xyxy_abs；校验失败 4xx |
| 空结果当无目标 | 禁止；空 suggestions 可存空列表，不改 annotation ready |

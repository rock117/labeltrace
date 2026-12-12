## 1. 文档与契约

- [x] 1.1 OpenSpec proposal / design / ai-assist delta
- [x] 1.2 `docs/guides/AI辅助推理Provider.md`
- [x] 1.3 `docs/guides/Assist-HTTP-JSON接口.md`

## 2. 数据模型

- [x] 2.1 `assist_models.provider`（默认 `local`）+ `provider_options`（JSONB 可空）+ 注释 + Alembic
- [x] 2.2 `ResolvedAssistWeight` / catalog 解析带回 provider 与 options
- [x] 2.3 管理端 API schema 暴露字段（UI 可后置）

## 3. Provider 实现

- [x] 3.1 `AssistProposal` + `AssistInferenceProvider` 协议与 registry
- [x] 3.2 `LocalAssistProvider`：封装现有 detect / segment-click
- [x] 3.3 `HttpJsonAssistProvider`：按接口文档调用远程
- [x] 3.4 `services.assist` 经 Provider 调用；Facade 做类别映射与 upsert

## 4. 验证

- [ ] 4.1 本地模型回归：本图建议 / 点选仍可用（部署后手测 / 跑既有 assist 测试）
- [x] 4.2 单测：HTTP JSON 响应归一 + registry base_url 回退

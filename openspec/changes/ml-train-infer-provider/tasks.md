## 1. 文档与契约

- [x] 1.1 OpenSpec proposal / design / training+inference delta
- [x] 1.2 `docs/guides/训练与推测Provider.md`
- [x] 1.3 `docs/guides/Train-Infer-HTTP-JSON接口.md`

## 2. 接口定义（不接真实实现）

- [x] 2.1 明确 `TrainProvider` / `InferProvider` 与 Context/Result 类型；注释 provider id 语义
- [x] 2.2 Registry：`mock` 可用；`local` / http_json 占位抛「尚未实现」；拒绝 `http`/`external` 作 id
- [ ] 2.3（后续）真实 local / HTTP 客户端实现
- [ ] 2.4（后续）可选 DB 列 `executor` 重命名为 `provider` + 管理 UI

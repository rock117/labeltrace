# 训练与推测 Provider

项目侧「训练」「推测」与标注台 [AI 辅助推理 Provider](./AI辅助推理Provider.md) 同一套产品语言：**按集成身份（provider id）插拔**，多种可并存；HTTP 只是可选驱动，不是 Provider 名。

远程契约：[Train-Infer-HTTP-JSON接口](./Train-Infer-HTTP-JSON接口.md)。  
OpenSpec：`openspec/changes/ml-train-infer-provider/`。

## 概念

| 名词 | 含义 |
|------|------|
| **Provider id** | 集成身份：`mock`、`local`、`acme_train`… |
| **Driver** | 实现方式，如本机进程、`http_json` |
| **Facade** | `ml_training` / `ml_inference`：组 Run、短 DB 会话、写产物与 `prediction_items` |
| **Job** | `model_train` / `model_infer`；claim 后关连接再调 Provider |

```text
创建 TrainingRun / InferenceRun（冻结 provider id）
        ↓ Job
   TrainProvider.run / InferProvider.run
        ├── mock（当前可用）
        ├── local（接口已定，实现后补）
        └── 具名远程 + http_json（接口已定，实现后补）
```

## 并存规则

- 不同 Run 可选不同 Provider；不靠「全站只能一家」。
- ENV / 设置里的默认值（历史名 `TRAIN_EXECUTOR` / `INFER_EXECUTOR`）只做**未指定时的兜底**。
- **禁止**用 `http`、`external` 当作 provider id（易与传输混淆）；远程请用具名 id。

## 与表字段

| 字段 | 说明 |
|------|------|
| `training_runs.executor` / `inference_runs.executor` | **存 provider id**（历史列名，语义已按 Provider） |
| `config.provider_options` | 可选：`driver`、`base_url`、`api_key_env`、`timeout_s`、远程路径等 |
| 密钥 | 只放服务器 ENV；options 里写 ENV **名** |

## 职责边界

**Provider**

- 训练：消费版本/类别/超参上下文 → metrics + 产物字节（或未来远程拉取后落 Blob）
- 推测：消费模型与资产列表 → 每图 shapes（绝对像素约定与辅助建议一致）

**Facade / Job**

- 权限、输入范围解析（library/dataset/assets）、进度写回、成功后登记 `ml_models`
- 推测结果只读；不写入工作区标注（与辅助「须采纳」分工不同）

## 现状与后续

| Provider | 状态 |
|----------|------|
| `mock` | 已实现 |
| `local` | 接口占位，调用会提示尚未实现 |
| 具名 + `http_json` | 接口与文档已定，客户端尚未实现 |

后续实现时：领域层仍只依赖 Provider 接口，禁止 `isinstance` 具体训练框架。

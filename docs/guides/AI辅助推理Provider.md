# AI 辅助推理 Provider

标注台「本图预测 / 智能点选 / 批量预测」的推理后端可插拔（产品用语对标 Label Studio Predictions）。产品上按**模型**选择后端，不按「全站唯一开关」锁死。

相关接口契约：[Assist-HTTP-JSON接口](./Assist-HTTP-JSON接口.md)。  
训练 / 推测同模式：[训练与推测Provider](./训练与推测Provider.md)。  
OpenSpec：`openspec/changes/assist-inference-provider/`。

## 概念

| 名词 | 含义 |
|------|------|
| **Provider id** | 集成身份，如 `local`、`acme_detect`。出现在 `assist_models.provider`。 |
| **Driver** | 实现方式。例如本地权重、可复用的 **HTTP JSON** 驱动。不是给用户看的主名称。 |
| **Facade** | `services.assist`：鉴权、取图、类别映射、写入 `assist_suggestions`。 |

```text
标注台选模型 → assist_models.provider
                    ↓
           AssistInferenceProvider
           ├── local（本机 ONNX / .pt）
           ├── 具名远程（内部可用 HTTP JSON 驱动）
           └── …
```

## 并存规则

- **多种 Provider 同时可用**：目录里可有本地 YOLO 与远程检测各一条；用户选哪条模型就走哪条的 Provider。
- **全局默认**：仅当模型未填 `provider` 时的兜底（默认 `local`）。禁止用全局设置覆盖模型行已声明的 Provider。
- **不做**：同一次请求多 Provider 结果融合。

## 模型行字段

| 字段 | 说明 |
|------|------|
| `provider` | 集成 id，默认 `local` |
| `provider_options` | JSON。**远程 HTTP**：用户填 `base_url`、`timeout_s`、`api_key_env`、`remote_model_id`、`driver=http_json`。**外部 Runner**：`python_bin`、`model_path`、`adapter`、可选 `device`/`dtype`/`listen_port`（禁止写死代码）；**勿填 base_url**，系统写 `http://127.0.0.1:{listen_port}` |
| `launch_command` | 只读；仅外部 Runner 由三件套拼出推荐启动命令（缺任一则为 null） |
| `source` | `upload` \| `ml_model` \| `preset` \| `remote` \| `external_runner`（已废弃 `path`）。详见 [智能标注模型说明](./智能标注模型说明.md) |
| 原有权重字段 | `local` 仍用 `weight_path` / Blob；远程/Runner 可将占位放在 options |

## 远程 HTTP vs 外部 Runner

| | 远程 HTTP | 外部 Runner |
|--|-----------|-------------|
| 产品入口 | 添加模型 → **远程 HTTP** | 添加模型 → **外部 Runner** |
| `source` | `remote` | `external_runner` |
| 你配什么 | 任意可达的 **`base_url`** | **推理引擎** + Python 路径 + 模型路径（端口由系统默认 9101，界面不填） |
| 谁起进程 | 对方/你自己已有服务 | 本机用配置的 python 起 `tools/assist_ext` |
| 标注时 | HTTP 调你填的 `base_url` | HTTP 调本机 `127.0.0.1:listen_port`（主进程不 import 该库） |

1. 超管走 **外部 Runner**，选 **推理引擎**（界面文案；内部写入 `adapter`，如 wevisone_vl），再填 Python 路径与模型路径。
2. 提交时服务端校验：Python 路径须为本机已有文件，模型路径须为本机已有文件或目录；不存在则报错、不入库。
3. 在本机执行推荐启动命令（见 `tools/assist_ext/README.md`）。
4. 新引擎：在 `assist_ext/adapters/` 加模块并注册，后台「推理引擎」下拉增加对应项（勿让用户手填内部 id）。
5. 若推理服务在别的机器、只给 HTTP 地址 → 用 **远程 HTTP**，不要用外部 Runner。

## 职责边界

**Provider 负责**

- 输入图像（及点选 marks）→ 候选几何列表（绝对像素 + `labelHint` / score）
- 超时、远程协议错误向上抛成可读失败

**Facade 负责**

- 数据集成员校验、BlobStore 读图、关闭 DB 后再推理
- 类名映射到数据集词表；采纳进工作区 shapes
- 预测须显式接受；失败不得冒充「无目标 ready」

## 产品里怎么切换

1. 超管 → **模型管理** → **添加模型** → **远程 HTTP** 或 **外部 Runner**（编辑时亦可切「本机权重 / 远程 HTTP / 外部 Runner」）。
2. 启用后，标注台预测 Tab / 批量弹窗下拉会出现该项；远程标 **· 远程**，Runner 在列表「来源」为 **外部 Runner**。
3. 用户选哪条模型，就走该行的 Provider；本地 / 远程 / Runner 可同时在目录里启用。

## 扩展一家新远程

1. 若对方能实现 [HTTP JSON 契约](./Assist-HTTP-JSON接口.md)：模型行设 `provider=<短名>`，`provider_options.driver=http_json` 与 `base_url` 等即可（后台 UI 会写入这些字段）。
2. 若协议特殊：新增适配器类并注册到 provider registry，`provider` 用集成名（不要叫 `http`）。
3. 密钥只放服务器 ENV，options 里写 `api_key_env` 名。

## 与本地 Detector 的关系

`AssistDetector` / `AssistSegmentor` 仍是 **local 内部** 的引擎抽象。外部集成不要在 Facade 里 `isinstance` 具体 YOLO 类；经 Provider 出口统一为预测结构。

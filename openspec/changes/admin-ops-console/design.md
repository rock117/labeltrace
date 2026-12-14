# Design

## Context

See proposal.md — Why。已有：独立 `frontend/src/admin` 壳；用户审核 API；通用 `/v1/admin/rows` 软删/恢复/硬删；`assist_models` 路径登记 + 标注台选型（`assist-model-catalog`）。登录已拦 `approval_status != approved`。

## Goals / Non-Goals

**Goals**

- 用户：`is_disabled` + 软删/恢复专用 Admin API 与 UI
- 素材：超管检索 API + 生命周期（复用 `mark_deleted` / `restore_deleted` / 既有硬删约束）
- 辅助模型：`description`、`source`（path|upload|ml_model）、上传与从 `ml_models` 引入；后台导航三页

**Non-Goals**

- 用户硬删、批量改密
- 素材内容在线预览剪辑
- 把项目「模型库」UI 合并进后台；仅允许显式引入权重
- 浏览器直传超大分段协议（P0 单请求上传 + 体积上限即可）

## Decisions

### D1. 用户禁用 vs 审核 vs 软删

| 状态 | 登录 | 前台可见 |
|------|------|----------|
| pending/rejected | 否 | 视软删过滤 |
| `is_disabled=true` | 否 | 是（未软删时成员关系仍在，但不能登） |
| `is_deleted=1` | 否 | 否 |

选定新增 `users.is_disabled`（布尔，默认 false），不与 `approval_status` 混用。登录与签发会话前检查：未删 ∧ approved ∧ !disabled。

### D2. 素材检索

`GET /v1/admin/assets`：`q`（filename ILIKE）、`media_kind`、`is_deleted`、`library_id?`、`project_id?`（经 library.project_id）、`limit`/`offset`。写操作：`POST .../soft-delete|restore|hard-delete`（body: assetId），硬删委托现有 asset 硬删逻辑（引用检查 + Blob 尽力删）。

### D3. 辅助模型来源

`assist_models` 扩展：

- `description` Text 可空
- `xal_type` String(64) 可空（官方预设的 X-AnyLabeling 类型提示；安装时写入；推理可按 ONNX 张量形状推断）
- `source` 枚举：`upload` | `ml_model` | `preset` | `remote`（已废弃 `path`）
  - `upload`：后台上传；`ml_model`：项目模型库；`preset`：官方预设；`remote`：远程 HTTP（`provider`≠`local`）
- `storage_backend` + `storage_key` 可空（upload / 从 ml 复制或引用时）
- `ml_model_id` 可空（逻辑引用，无强 FK 或 ON DELETE SET NULL）
- 解析权重：upload/ml_model 优先 `storage_key` via BlobStore.`local_file`；preset 用 `weight_path`（相对 ASSIST_WEIGHTS_DIR）+ 可选 `weight_url`；remote 不解析本机权重；`ResolvedAssistWeight.xal_type` 透传检测器
- 标注台/后台目录可见源：`CATALOG_SOURCES = ASSIST_MODEL_SOURCES = {upload, ml_model, preset, remote}`（推理只认目录启用项，无 ENV 冷启动兜底）

上传：`POST /v1/admin/assist-models/upload` multipart → BlobStore。  
- detect：字段 `file` → key `assist_models/{uuid}/{filename}`  
- segment：字段 `encoder` + `decoder` → `{uuid}/{stem}.encoder.onnx` 与同目录 `.decoder.onnx`；`storage_key` 存 encoder，解析时按约定找 decoder  
从项目引入：`POST .../from-ml-model` body `{ mlModelId, displayName?, description?, kind, isDefault? }`，校验文件存在后写定位（P0 仍以 detect 为主）。  
官方预设：`backend/app/assist/presets.json`（可由 `scripts/sync_xal_presets.py` 同步：**客户端** `models.yaml` ONNX 动物园 + **X-AnyLabeling-Server** Remote 模型如 WeVisOne-VL；含 `provider` / `xal_type` / `runnable`）。Server 侧模型默认在对方 `models.yaml` 注释掉，且多为 HuggingFace VLM，无 Release ONNX 直链。`GET /v1/admin/assist-models/presets`；`POST .../presets/{slug}/download|install` **入队** `assist_preset_install`（payload: `mode`/`slug`/`actor_id`/`download_urls`；`project_id=null`）；handler 按文件下载并更新进度（result 含字节/速度/`download_urls`/`current_url`），`install` 成功后登记 `source=preset`。任务详情 UI 展示「下载地址」。UI 按 provider 分组；入队后引导去「任务」。

### D4. 前端导航

`AdminShell` 导航：用户管理 `/admin/users`、素材管理 `/admin/assets`、模型管理 `/admin/assist-models`、任务 `/admin/jobs`；「数据行」移到 `/admin/rows` 可选保留链接「高级 / 表工具」。  
模型管理 UI：列表/添加双页签；添加优先「官方目录」一键安装，其次上传或 `GET /v1/admin/ml-models-pickable` 勾选（slug 可服务端自动生成）；不以路径字符串/UUID 粘贴为主路径。

列表展示名：任务列表/详情与素材列表 MUST 返回并优先展示 `project_name`、`created_by_username`（批量解析）；id 可作次要信息（详情或 title），禁止仅截断 UUID 作为主文案。

## Risks / Trade-offs

- [大权重上传占请求] → 上限（如 512MB）+ 同步路由 `run_in_threadpool`；DB 会话不跨上传
- [ml_model 删除后目录悬空] → 解析失败显式错误；列表可标 source
- [禁用用户仍占会员] → 接受；文档说明需另行移出项目

## Migration Plan

1. Alembic：`users.is_disabled`；`assist_models` 新列  
2. 部署后旧目录项 `source=path`  
3. 回滚：忽略新列/UI；登录不读 disabled 则仅软删/审核仍生效

## Open Questions

- ~~上传体积与是否允许 segment（双文件）上传~~：已支持 segment 双 ONNX 上传；单文件体积上限仍适用。

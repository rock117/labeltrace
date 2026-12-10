# Proposal

## Why

标注台 AI 辅助目前只能靠服务端环境变量钉死一套检测/分割权重，用户无法在产品里切换模型；运维也只能改 `.env` 重启。需要在**后台可维护模型目录**，并在标注台提供可选列表，同时继续与侧栏「项目模型 / 训练」解耦。

## What Changes

- 新增**平台级辅助模型目录**（检测 YOLO、点选 SAM 等）：后台（平台超管）可增删改、启用/停用、指定权重路径或可下载 URL、展示名与默认项。
- 标注台「建议」相关入口提供**模型下拉**（检测用于本图建议/批量；分割用于智能点选）；请求携带所选 `modelId`；未选时用目录中的默认项，目录为空时明确报错（须后台配模型；不再回退 `ASSIST_*`）。
- 成员可读「已启用」模型列表（只读）；仅平台超管可改目录。
- **不**把项目 `ml_models` 自动并进该列表（边界保持；后续可另 change 挂接训练产物）。
- 权重文件仍不进 git；目录存元数据，文件落在 `ASSIST_WEIGHTS_DIR` 或显式绝对路径。

## Capabilities

### New Capabilities

- `assist-model-catalog`：平台辅助模型目录的配置、列表与标注台选型契约（含默认项、启用态、按 kind 过滤）。

### Modified Capabilities

- （无 `openspec/specs/` 主库条目；行为增量挂在本 change 的 `assist-model-catalog`，并依赖已实现的 `ai-assist-annotate` 建议/推理路径。）

## Impact

- 后端：新表 + Alembic；`/v1/admin/assist-models` CRUD；`GET /v1/assist-models`（或挂在 assist 下）供标注台；`suggest-image` / `suggest-click` / `batch` 落实 `modelId`。
- 前端：超管后台模型管理页（或 Admin 子页）；标注台建议 Tab / 批量 Modal 增加模型选择。
- 配置：`ASSIST_*` 仅作权重目录/设备/下载等运维参数或一次性导入脚本，不当运行时第二条加载路径。
- 文档：`docs/guides/` 补后台配置与标注台选型说明。

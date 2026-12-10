# Design

## Context

See proposal.md — Why。现网 AI 辅助已由 `ai-assist-annotate` 落地：推理走 `AssistDetector` / `AssistSegmentor`，权重来自 `ASSIST_DETECT_WEIGHT_PATH` / `ASSIST_WEIGHTS_DIR` 等环境变量；标注台无选型 UI。平台超管后台已有 `AdminPage` / `AdminUsersPanel` 与 `require_platform_admin`。仍与 `ml_models`（训练/推测）解耦。

## Goals / Non-Goals

**Goals**

- 表驱动的平台辅助模型目录 + 超管 CRUD UI
- 标注台按 kind 下拉；API 落实 `modelId`
- 目录空时明确报错，须后台配置启用模型（不再 ENV 冷启动兜底）

**Non-Goals**

- 自动同步项目训练产物进目录
- 浏览器上传大权重到 Blob（P0 可用服务器路径；上传可后续）
- 多租户「每项目私有目录」（本 change 仅平台级）

## Decisions

### D1. 存储：表 `assist_models`

| 方案 | 说明 |
|------|------|
| **选定：一表一文件** | `assist_models`：`id` UUID PK；`slug` 唯一短名；`display_name`；`kind` detect\|segment；`weight_path`；`weight_url` 可空；`enabled`；`is_default`；`sort_order`；软删。同 kind 默认唯一用部分唯一索引或应用层事务保证。 |
| 仅 YAML/ENV | 无产品后台 → 否 |
| 复用 `ml_models` | 与实验训练耦合 → 否 |

符合 `schema-one-table-per-file`；迁移含 COMMENT。

### D2. API

```
# 超管
GET/POST   /v1/admin/assist-models
PATCH/DELETE /v1/admin/assist-models/{id}

# 标注可用（写辅助权限）
GET /v1/assist-models?kind=detect|segment   → 仅 enabled

# 已有（落实 modelId）
POST .../assist/suggest-image|suggest-click|batch  + modelId?
```

解析顺序：`modelId` → 目录启用项 → kind 默认；目录无可用项则 Validation 错误（不回退 `ASSIST_*`）。

### D3. 推理接线

`get_assist_detector(model_id?)` / segmentor：按目录项 `weight_path`（绝对或相对 `ASSIST_WEIGHTS_DIR`）选 `.pt` / `.onnx`；缓存 key 含 model id，换模型不串缓存。

### D4. UI

- 超管：Admin 增加「辅助模型」页（列表 + 表单：kind、路径、启用、默认）。
- 标注台：建议 Tab / 批量 Modal 检测下拉；工具轨点选旁或建议 Tab 分割下拉。选型持久化可放 `labeltrace.project` 下 `assist: { detectModelId, segmentModelId }`（换项目清空，符合归属嵌套）。

### D5. 批量与范围

批量预标的 `modelId` 写入 job payload；worker 按 payload 解析，禁止前端为换模型去拉全库（与 `prefer-server-side-bulk` 一致）。

## Risks / Trade-offs

- [错误路径/权限] → 加载前 `Path.is_file()`；失败可读错误 + 日志  
- [默认项冲突] → 设默认时同 kind 清其它默认，同事务  
- [CPU 多模型常驻] → LRU 按 model id 限制槽位（沿用现缓存上限并扩 key）

## Migration Plan

1. Alembic 建表；可选一次性脚本把当前 `ASSIST_DETECT_*` 导入为默认 detect（若路径存在）  
2. 部署后超管须在「模型管理」启用模型；目录空则推理明确报错  
3. 回滚：恢复旧解析链（含 ENV）需改代码回退，非配置开关

## Open Questions

- 权重文件是否要在超管 UI「上传到 ASSIST_WEIGHTS_DIR」：本 change 可只填路径；上传另开任务若需要。

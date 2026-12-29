# Design

## Context

LabelTrace 已有不可变 `DatasetVersion`、YOLO export job、`JobBackend`、`BlobStore`。本 change 在之上增加 Model / TrainingRun / InferenceRun，执行器可插拔，P0 仅 mock。

## Goals / Non-Goals

**Goals**

- 模型库统一展示导入与训练产物
- 训练绑版本；推测绑模型 + 显式输入
- Mock 跑通：创建 → 进度 → 结果/模型 → UI
- 领域层不 `isinstance` 具体执行器（同 BlobStore）

**Non-Goals**

- Local/External 真实训练与推理实现（接口与配置位先留）
- 推测结果写入工作区 / 预标采纳
- 多卡调度、实验对比看板、在线推理 API 对外服务

## Decisions

### D1. 三实体分离

| 实体 | 职责 |
|------|------|
| `models` / `model_files` | 项目级注册；`source=import\|training` |
| `training_runs` | 实验过程；成功后自动建 Model |
| `inference_runs` / `prediction_items` | 推测任务与按 asset 结果 |

Version 只读；Run/Model 不回写版本。

### D2. 执行器

```
TRAIN_EXECUTOR / INFER_EXECUTOR = mock | local | external
```

创建 Run 时可覆盖（仅 project owner）。抽象：

- `TrainExecutor.run(ctx) -> TrainResult(metrics, artifacts[])`
- `InferExecutor.run(ctx) -> yields PredictionBatch`

Mock：短延迟、假 metrics、假 `.pt` 字节、假 rect；类别来自版本 `classes`（训练）或 Model 冻结的 `classes_json`（推测，A 方案）。

### D3. 训练与导出

P0 mock **不依赖**真实 YOLO zip；`config` 记录 `version_id` 即可。Local/External 阶段再强制 reuse export。

### D4. 推测输入

`input_kind` + `input_ref` JSON，禁止路径猜测：

- `library` → `{ library_id }`（仅 `image`/`frame`）
- `dataset` → `{ dataset_id }`
- `assets` → `{ asset_ids: uuid[] }`（有上限，如 ≤200/次）

视频 asset 跳过；缺图则跳过并记 warning 计数。

### D5. 类别（方案 A）

- 训练：用 version.classes 冻结进 run + 生成的 model.`classes_json`
- 导入：请求体可带 `classes`；缺省空数组，推测 mock 用占位名
- 推测结果 shapes 使用冻结 classes 的 id/name

### D6. API（概念）

```
GET       /v1/projects/{pid}/models         可重复 tag_ids 并集，仅查 ml_model_tags，先筛后分页，返回 tags
POST      /v1/projects/{pid}/models/import   (multipart weights)
GET       /v1/models/{id}                    含 tags
GET/PUT   /v1/models/{id}/tags               共用项目词表；PUT 仅负责人
GET       /v1/models/{id}/files/{fileId}/download
DELETE    /v1/models/{id}                   (owner)

POST      /v1/versions/{vid}/training-runs
GET       /v1/projects/{pid}/training-runs
GET       /v1/training-runs/{id}

POST      /v1/projects/{pid}/inference-runs
GET       /v1/projects/{pid}/inference-runs
GET       /v1/inference-runs/{id}
GET       /v1/inference-runs/{id}/predictions  (分页)
```

Job：`model_train` / `model_infer`；claim 后关 Session 再跑 mock（短任务可同进程，仍避免长占连接）。

### D7. UI

- 侧栏「模型」；「推测」分组为推测列表 / 新建推测
- 版本详情：「训练」→ 创建 training run
- 模型行：「推测」→ `/infer/new?model=`
- `/infer/:id`：整页结果网格（缩略图 + 框数/类别）；点图弹层叠加 bbox + 类别/score/坐标，只读

### D8. 表文件

一表一文件：`model.py`、`model_file.py`、`training_run.py`、`inference_run.py`、`prediction_item.py`；注释含主键/索引/关系；迁移含 COMMENT。

## Risks / Trade-offs

- Mock 假权重不能真训 → 文档标明；切换 executor 后契约不变
- 大库全量推测 → 必须分页扫资产 + prediction 分页；P0 可 limit 最大张数（如 100）防拖垮
- 自动登记 Model 可能产生噪音 → P0 接受；日后加「发布到模型库」开关

## Migration Plan

Alembic 0035（或下一序号）建五表；配置默认 mock；无数据回填。

## Open Questions

- （已定）执行器默认 + 创建覆盖；类别方案 A；P0 结果只读

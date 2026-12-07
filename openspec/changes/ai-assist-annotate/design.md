# Design

## Context

See proposal.md — Why。标注台在 [`AnnotatePage.tsx`](frontend/src/pages/AnnotatePage.tsx) / [`AnnotatorCanvas.tsx`](frontend/src/annotation/AnnotatorCanvas.tsx)；异步任务走 `JobBackend=pg`；二进制走 BlobStore。参考实现：本机 `C:\rock\coding\code\opensource\ai\X-AnyLabeling` 的 `anylabeling/services/auto_labeling/`（`Model` + YAML 配置 + ONNX 引擎 + `predict_shapes` / `set_auto_labeling_marks`），UI 仅借鉴交互语义，不迁 Qt。

与 `model-train-infer` 边界：侧栏模型/训练/推测是项目实验产物；本能力是**标注台内置辅助**，默认用官方/缓存 ONNX 权重，不读写 `ml_models`。

## Goals / Non-Goals

**Goals**

- 三种入口共用建议层与采纳 API
- 真实本地推理（YOLO 检测：ONNX 或 Ultralytics `.pt`；SAM2 点选：ONNX），权重可配置/可下载缓存
- 批量走 Job；点选/本图短推理不长占 DB 连接
- 产品级标注台交互（工具态、建议叠层、侧栏接受/拒绝）

**Non-Goals**

- 移植 X-AnyLabeling 全部模型目录与 Qt AutoLabelingWidget
- mock 执行器冒充成功
- 视频 SAM / track / AMG「分割一切」作为 P0 必做
- 自动把建议标成 `ready`；推测 Run 页一键灌入工作区（可另 change）

## Decisions

### D1. 建议层存储

| 方案 | 说明 |
|------|------|
| **选定：表 `assist_suggestions`** | `(dataset_id, asset_id)` + `shapes_json` + `source`（click/image/batch）+ `job_id?` + `created_at`；一成员一行或按 run 多行以最新为准。接受时合并进 annotation shapes 后可删/标记 consumed。 |
| 仅前端内存 | 批量与刷新丢失 → 否 |
| 复用 prediction_items | 与推测 Run 耦合 → 否 |

软删除与前台过滤遵循现有 `is_deleted` 约定。

### D2. 推理栈（对齐 X-AnyLabeling，精简子集）

```text
AssistModelRegistry (yaml configs)
        │
        ├─ YoloOnnxDetector   ← 参考 __base__/yolo.py + OnnxBaseModel
        └─ Sam2OnnxSegmentor  ← 参考 segment_anything_2.py（encoder+decoder）
                │
         onnxruntime (CPU 默认；CUDA EP 可配)
```

- 默认检测：`yolov8n.onnx`（配置可改 path/URL，缓存到 `ASSIST_WEIGHTS_DIR`）
- 默认点选：`sam2.1_hiera_tiny` encoder/decoder ONNX（同 X-AnyLabeling release URL 或本地路径）
- 输出：检测 → `rect`（xyxy_abs）；点选默认 → 若数据集启用 `polygon` 则 polygon，否则外接 `rect`
- **不**在领域层 `isinstance` 具体 ORT Session；经 `AssistDetector` / `AssistSegmentor` 抽象

### D3. API（概念）

```
POST /v1/datasets/{id}/assist/suggest-image   { assetId, conf?, iou?, modelId? }
POST /v1/datasets/{id}/assist/suggest-click  { assetId, marks:[{type,data,label}], output?, modelId? }
POST /v1/datasets/{id}/assist/batch          { scope, assetIds?, conf?, iou?, modelId?, maxAssets? }
GET  /v1/datasets/{id}/assist/jobs/{jobId}
GET  /v1/datasets/{id}/assets/{assetId}/assist-suggestions
POST /v1/datasets/{id}/assets/{assetId}/assist-suggestions/accept  { indices[] | all }
POST /v1/datasets/{id}/assets/{assetId}/assist-suggestions/reject  { indices[] | all }
```

权限：与标注写入一致（owner|annotator）；viewer 只读建议可选，P0 与写权限相同即可。版本只读：全部 403/422。

### D4. 页面交互

```text
工具栏: [几何工具…] | 智能点选 | 本图建议 | 批量预标…
画布: 工作区 shapes（实线）+ 建议（虚线/不同描边）
侧栏: 「建议」列表 — 类名/score、接受、拒绝、改映射类
智能点选: 工具态；点击发 mark；返回后进入「待接受」；空格接受 / Esc 拒绝（可再调）
批量: Modal（范围 + conf/iou + 最多张数）→ toast 任务 id → 胶片条角标
```

切图：清空本图未接受的 click 临时建议；已持久化的 batch/image 建议随 GET 加载。

### D5. 类别映射

检测模型 `classes[]`（如 COCO）与数据集启用 classes：**按名称精确匹配**（大小写不敏感可配）。未匹配项 `classId=null` + `labelHint`；接受 API 若缺 classId 则 422，迫使 UI 先选类。点选建议无类名时用当前 `activeClassId`。

### D6. 长 IO 与进程

- HTTP 本图/点选：`get_db` 取 asset 元数据 → expunge → close → BlobStore.get / local_file → 推理 → 写建议用新 Session
- Job `assist_batch`：claim 后关连接再循环；每张短开 Session 写建议
- SAM2 encoder 嵌入：进程内按 `(asset_id, content_hash)` LRU 缓存，降低连点延迟

### D7. 依赖与部署

- `requirements` 增加：`onnxruntime`（或 `onnxruntime-gpu` 由部署选择）、`opencv-python-headless`、`numpy`
- 权重不进 git；文档说明首次下载或挂载 `ASSIST_WEIGHTS_DIR`
- Docker 镜像可含可选 download 脚本；缺权重时功能入口显示配置错误而非假数据

### D8. 与 bootstrap design 同步

实现时更新 bootstrap `design.md` 中「智能辅助标注不在当前范围」为已纳入 `ai-assist-annotate`，避免文档撒谎。

## Risks / Trade-offs

- [CPU 上 SAM2/YOLO 慢] → 默认 tiny/n；批量限流 `maxAssets`；点选靠 embedding 缓存
- [COCO 类与业务类不对齐] → 强制映射后再接受，避免脏 classId
- [ORT 体积与镜像变大] → 文档标明；可拆 `requirements-assist.txt` 可选安装，但缺省安装时入口须明确「未安装推理依赖」
- [许可证/权重来源] → 使用 Ultralytics/Meta 与 X-AnyLabeling 已分发的 ONNX URL，在指南注明来源

## Migration Plan

1. Alembic：建 `assist_suggestions`（及可选 `assist_batch_runs` 若需独立于 jobs 表展示）
2. 配置默认模型 id + 空权重目录；CI 可用小 ONNX fixture 或跳过 GPU 测、单测 mock **仅测 API 接线时用 fixture 权重**，产品路径禁止随机假框
3. 前端工具栏与建议层；指南段落
4. 回滚：关入口 + 停用 job handler；表可留

## Open Questions

- （实现期可定）自定义 `.onnx` 上传到权重目录的管理 UI 是否要做 — P0 仅配置/文件路径即可

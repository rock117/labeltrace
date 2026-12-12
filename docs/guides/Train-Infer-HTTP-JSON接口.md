# Train / Infer HTTP JSON 接口规范

LabelTrace 调用**远程训练 / 推测服务**时的可复用 HTTP JSON 契约（驱动名 `http_json`）。  
产品侧使用**具名 Provider id**，不要配置成笼统的 `http` / `external`。

总览：[训练与推测Provider](./训练与推测Provider.md)。  
辅助标注用的短推理契约见 [Assist-HTTP-JSON接口](./Assist-HTTP-JSON接口.md)（路径与语义不同，勿混用）。

## 约定

| 项 | 要求 |
|----|------|
| 协议 | HTTPS 推荐；JSON UTF-8 |
| 鉴权 | `Authorization: Bearer <token>`（token 来自服务器 ENV，`api_key_env`） |
| 训练 | **异步**：创建 job → 轮询状态 → 取产物元数据/下载 |
| 推测 | P0 可同步批量；大数据量 MAY 异步（同训练 job 形） |
| 坐标 | 推测框为**图像绝对像素** `bbox=[x1,y1,x2,y2]` |
| 错误 | 非 2xx：`{ "detail": "…" }`；训练失败用 job `status=failed` + `error` |

`config.provider_options` 示例：

```json
{
  "driver": "http_json",
  "base_url": "https://ml.example.com",
  "timeout_s": 120,
  "api_key_env": "ACME_ML_TOKEN",
  "train_path_prefix": "/v1/train",
  "infer_path_prefix": "/v1/infer"
}
```

以下路径默认挂在 `base_url` 下；可用 options 覆盖前缀。

---

## 训练

### `POST /v1/train/jobs`

创建远程训练任务。

#### 请求

```json
{
  "jobName": "lt-train-<runId>",
  "dataset": {
    "versionId": "<uuid>",
    "classes": [{ "id": "…", "name": "person", "idx": 0 }],
    "exportHint": "yolo_zip_url_optional"
  },
  "config": {
    "epochs": 50,
    "imgsz": 640,
    "model": "yolo11n.pt"
  },
  "callback": null
}
```

| 字段 | 说明 |
|------|------|
| `dataset.classes` | LabelTrace 冻结的类别快照 |
| `dataset.exportHint` | 可选；未来可传已导出数据集的可拉地址（本阶段可空） |
| `config` | 与 TrainingRun.config 对齐的超参子集 |

#### 响应 `202` / `200`

```json
{
  "remoteJobId": "rj_123",
  "status": "queued"
}
```

### `GET /v1/train/jobs/{remoteJobId}`

```json
{
  "remoteJobId": "rj_123",
  "status": "running",
  "progress": { "epoch": 3, "totalEpochs": 50, "message": "…" },
  "metrics": null,
  "error": null,
  "artifacts": []
}
```

`status`：`queued` | `running` | `succeeded` | `failed` | `cancelled`。

成功时示例：

```json
{
  "status": "succeeded",
  "metrics": { "map50": 0.42 },
  "artifacts": [
    {
      "kind": "weights",
      "filename": "best.pt",
      "downloadUrl": "https://…/best.pt",
      "contentType": "application/octet-stream"
    }
  ]
}
```

LabelTrace 实现客户端时：拉取 `downloadUrl`（或约定的 blob 接口）写入 BlobStore，再登记 `ml_models`。**本阶段不实现客户端。**

---

## 推测

### `POST /v1/infer/runs`（同步批量，P0 推荐形）

#### 请求

```json
{
  "modelId": "remote-or-lt-model-ref",
  "conf": 0.25,
  "iou": 0.45,
  "classes": [{ "id": "…", "name": "person", "idx": 0 }],
  "images": [
    {
      "assetId": "<uuid>",
      "width": 1920,
      "height": 1080,
      "image": { "mimeType": "image/jpeg", "base64": "…" }
    }
  ]
}
```

单次 `images` 条数建议 ≤ 平台 `max_assets`（与现网推测上限一致量级）。

#### 响应 `200`

```json
{
  "predictions": [
    {
      "assetId": "<uuid>",
      "shapes": [
        {
          "type": "rect",
          "bbox": [10, 20, 100, 200],
          "score": 0.9,
          "labelHint": "person",
          "classId": null
        }
      ]
    }
  ],
  "processed": 1,
  "skipped": 0
}
```

`shapes` 约定与辅助建议 / 推测 mock 一致（`rect` / `polygon` / `obb` / `classification`）。  
`labelHint` 由 LabelTrace 按模型冻结 classes 映射；可回传已知 `classId`。

### 异步推测（可选，同训练 job 形）

- `POST /v1/infer/jobs` → `remoteJobId`
- `GET /v1/infer/jobs/{id}` → `status` + 完成后的 `predictions`

---

## 错误与自检

| HTTP | 含义 |
|------|------|
| 400 | 参数非法 |
| 401 / 403 | 鉴权 |
| 404 | job/模型不存在 |
| 409 | 状态不允许 |
| 5xx / 超时 | 失败；训练 job 应能 poll 到 `failed` |

实现方自检：

1. 训练能否 create → poll → succeeded 并给出可下载 weights？  
2. 推测空图是否返回该 asset 的 `shapes: []` 且计入 processed？  
3. 是否不用 404 表示「没框」？  
4. Provider 配置是否用具名 id 而非 `http`？

# Assist HTTP JSON 接口规范

LabelTrace 调用**远程推理服务**时的可复用 HTTP JSON 契约（驱动名 `http_json`）。  
产品配置里使用**集成 Provider id**（如 `acme_detect`），不要把「Http Provider」当成唯一产品名；多家远程可共用本契约，或各自写适配器。

总览见 [AI辅助推理Provider](./AI辅助推理Provider.md)。

## 约定

| 项 | 要求 |
|----|------|
| 协议 | HTTPS 推荐；JSON UTF-8 |
| 鉴权 | `Authorization: Bearer <token>`（token 来自服务器 ENV，由 `api_key_env` 指出）或实现方约定的等价头 |
| 坐标 | **图像绝对像素**；`bbox` 为 `[x1,y1,x2,y2]`（左上、右下） |
| 时间 | 同步请求-响应（P0）；批量异步另议 |
| 错误 | 非 2xx 时 body 建议 `{ "detail": "可读原因" }` |

`provider_options` 示例：

```json
{
  "driver": "http_json",
  "base_url": "https://infer.example.com",
  "timeout_s": 60,
  "api_key_env": "ACME_ASSIST_TOKEN",
  "remote_model_id": "yolo11n-det"
}
```

`base_url` 不含尾斜杠；下列路径拼在其后。

---

## `POST /v1/detect`

本图检测（对应标注台「本图自动标注」中的检测类模型）。

### 请求

```json
{
  "modelId": "yolo11n-det",
  "conf": 0.25,
  "iou": 0.45,
  "imageWidth": 1920,
  "imageHeight": 1080,
  "image": {
    "mimeType": "image/jpeg",
    "base64": "<标准 base64，不含 data: 前缀>"
  }
}
```

| 字段 | 必填 | 说明 |
|------|------|------|
| `modelId` | 建议 | 远程侧模型 id；LabelTrace 传 `remote_model_id` 或目录 id |
| `conf` / `iou` | 否 | 与标注台一致 |
| `imageWidth` / `imageHeight` | 是 | 解码后像素尺寸；与 bbox 坐标系一致 |
| `image.base64` | 是* | 与 `image.url` 二选一；P0 LabelTrace 客户端发 base64 |
| `image.url` | 是* | 远程可拉的短时 URL（若实现方支持） |
| `image.mimeType` | 建议 | 默认 `image/jpeg` |

### 成功响应 `200`

```json
{
  "items": [
    {
      "type": "rect",
      "bbox": [100.0, 200.0, 300.0, 400.0],
      "score": 0.91,
      "labelHint": "person"
    },
    {
      "type": "obb",
      "cx": 150,
      "cy": 160,
      "w": 40,
      "h": 20,
      "angle": 15.0,
      "score": 0.8,
      "labelHint": "box"
    },
    {
      "type": "classification",
      "score": 0.77,
      "labelHint": "cat"
    },
    {
      "type": "polygon",
      "points": [[10, 10], [20, 10], [20, 20]],
      "score": 0.6,
      "labelHint": "region"
    }
  ]
}
```

| `type` | 几何字段 |
|--------|----------|
| `rect` | `bbox`：[x1,y1,x2,y2] |
| `polygon` | `points`：`[[x,y],…]` 至少 3 点 |
| `obb` | `cx,cy,w,h,angle`（角度为度，与 LabelTrace obb 一致） |
| `classification` | 无框；整图类 |

`labelHint`：类名字符串，由 LabelTrace 映射到数据集 `classId`（对不上则 classId 空）。  
可选回传 `classId`（UUID 字符串）——仅当远程已知 LabelTrace 词表时；否则省略。

无目标：返回 `"items": []`（仍算成功）。**不要**用 404 表示「没框」。

---

## `POST /v1/segment-click`

点选分割（对应「智能点选」）。

### 请求

```json
{
  "modelId": "sam2-tiny",
  "output": "polygon",
  "imageWidth": 1920,
  "imageHeight": 1080,
  "image": {
    "mimeType": "image/jpeg",
    "base64": "…"
  },
  "marks": [
    { "type": "point", "data": [120.5, 340.0], "label": 1 }
  ]
}
```

| 字段 | 说明 |
|------|------|
| `output` | `polygon` 或 `rect`（外接框） |
| `marks[].data` | 点为 `[x,y]` 绝对像素；`label`：1 前景 / 0 背景（与现网一致） |

### 成功响应 `200`

同 detect：`items` 中主要为 `polygon` 或 `rect`。`labelHint` 可空字符串（点选类常由用户当前类别决定，LabelTrace Facade 会填 `classId`）。

---

## 错误

| HTTP | 含义 |
|------|------|
| 400 | 参数/图像无法解码/坐标非法 |
| 401 / 403 | 鉴权失败 |
| 404 | **模型或路由不存在**（不是「没检测到目标」） |
| 408 / 504 | 超时 |
| 500 | 实现方内部错误 |

```json
{ "detail": "model not loaded" }
```

LabelTrace：非 2xx 或 JSON 无法解析 → 请求失败并打日志，不写正式标注。

---

## 实现方自检

1. 用一张已知尺寸图打 `/v1/detect`，框是否落在目标上（绝对像素）？  
2. 空场景是否返回 `items: []` 且 200？  
3. 错误是否带可读 `detail`，且不把「无框」当成 404？  
4. 是否不要求 LabelTrace 在请求里传明文长期密钥（用 Bearer + 服务端 ENV）？

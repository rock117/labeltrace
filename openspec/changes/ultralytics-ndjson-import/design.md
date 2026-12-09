# Design: Ultralytics NDJSON 导入

## Goals

1. 上传 Platform `.ndjson` 即可得到与 YOLO zip 导入同质的数据集。
2. 五种任务类型与现有 zip codec 对齐。
3. D11：DB 会话不绑长下载；去重与 `library_visible=false` 与 zip 一致。

## Format（[Ultralytics NDJSON](https://docs.ultralytics.com/datasets/detect/)）

1. **首行** `type: "dataset"`：`task`、`name`、`class_names`（`"0"|"1"|…`）、pose 可选 `kpt_shape`。
2. **后续** `type: "image"`：`file`、`url`、`width`/`height`、`split`、`annotations`。

| task | annotations 键 | 行格式（归一化） | 内部类型 |
|------|----------------|------------------|----------|
| detect | `boxes` | `[cls, cx, cy, w, h]` | `rect` |
| segment | `segments` | `[cls, x1, y1, …]` | `polygon` |
| obb | `obb` | `[cls, x1,y1,…,x4,y4]` | `obb` |
| pose | `pose` | `[cls, cx,cy,w,h, kx,ky,v, …]` | `keypoint` |
| classify | `classification` | `[cls]`（可多项） | `classification` |

未知 `type` → 整次失败。`task` 与注解键不匹配 → 失败。

## Decisions

### D1. API

- 复用 `POST …/dataset-imports`；扩展名 `.ndjson`/`.jsonl` 走 NDJSON 管线。
- **任务类型从文件首行 `task` 解析**；UI/API 不强制选手动类型。若仍传 `profile`，须与 `task` 一致。

### D2. Job

- 落盘 NDJSON → 入队 **`ndjson_import`**（后台任务，与 zip 的 `yolo_import` 并列）。
- Handler：解析后逐张下载图（超时/大小上限/仅 http(s)，**下载时不持有 DB**）→ hash → BlobStore → 短 Session 写成员/标注。

### D3. 几何转换

- 复用 zip 导入已有归一化→内部绝对坐标 helpers / codec，避免分叉。
- pose：`kpt_shape` 缺省则从首条 pose 行推断点数；与 zip 策略一致。

### D4. 失败

- 缺 dataset 行、无 url、下载失败、框/点非法、cls 越界、profile≠task → **整次 failed**。

### D5. 限制

- 单图大小上限对齐现有上传；图片数软上限防拖垮；签名 URL 约 7 天有效（文档写明）。

## Risks

- CDN 过期 / 出站不通 → 明确错误文案。
- 与 zip 两套入口 → 共享「写数据集」层。

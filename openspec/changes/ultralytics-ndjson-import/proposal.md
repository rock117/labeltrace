# Proposal: Ultralytics Platform NDJSON 数据集导入

## Why

用户从 Ultralytics Platform 导出的 `*.ndjson`（如 `coco8.ndjson`）无法用现有 YOLO zip 导入。该格式一行一 JSON：首行数据集元数据 + 类别，后续行为带 CDN `url` 与归一化标注的图片记录。需要产品内可直接导入，落到与 zip 导入同等的数据集/类别/标注结果。

## What Changes

- 新增 **NDJSON 导入**路径（与现有 zip / 服务器加载并列）：上传 `.ndjson`（或 `.jsonl`），异步任务解析、按 `url` 拉取图像、按 `class_names` 复用/新建项目类别、写入成员划分与工作标注。
- 支持与 zip 相同的任务类型：`detect` / `segment` / `obb` / `pose` / `classify`（按文件 `task` + 对应 annotations 键解析）。
- 任务类型：以文件首行 `task` 为准；请求 `profile` MUST 与之一致。
- 导入记录可追溯；素材默认 `library_visible=false`；内容哈希去重与 zip 一致。

## Capabilities

### Modified Capabilities

- `dataset-import`：增加 Ultralytics NDJSON 导入契约与 Scenario（全任务类型）

## Impact

- 后端：解析 + 下载图像（短 DB 会话外 IO）+ Job；API 按扩展名分支
- 前端：数据集导入弹层增加 NDJSON 入口
- 文档：补 NDJSON 格式与 CDN 过期说明

## Out of scope

- 官方 COCO JSON（`instances_*.json`）
- depth / semantic 等 Platform 扩展任务
- 无 `url`、仅本地路径的包（须另传图）

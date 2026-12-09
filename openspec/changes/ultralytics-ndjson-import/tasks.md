# Tasks: ultralytics-ndjson-import

## 1. 解析与领域写入

- [x] 1.1 NDJSON 解析：dataset / image 行；`class_names` 排序；按 task 校验注解键
- [x] 1.2 几何：`boxes`→rect、`segments`→polygon、`obb`→obb、`pose`→keypoint、`classification`→classification（复用 zip 归一化转换）
- [x] 1.3 下载 `url`（超时/大小/仅 http(s)），hash 去重，`library_visible=false`
- [x] 1.4 `ensure_classes_from_names` + 成员 split + 标注；Job 短 Session；失败整次 failed

## 2. API

- [x] 2.1 `POST …/dataset-imports` 识别 `.ndjson`/`.jsonl`；**task 从文件解析**（不强制选手动类型）；入队 `ndjson_import`
- [x] 2.2 导入记录 `stats.format=ndjson`；非空数据集拒绝

## 3. UI 与文档

- [x] 3.1 导入弹层增加 NDJSON 入口（**无需**选手动类型）
- [x] 3.2 文档：五种任务注解键 + CDN 约 7 天过期 + 后台任务
- [x] 3.3 单测：解析样例 / coco8（若本机有）/ 缺 url

## 4. 可观测

- [x] 4.1 导入启动 `record_audit`；failed 走既有 job.failed

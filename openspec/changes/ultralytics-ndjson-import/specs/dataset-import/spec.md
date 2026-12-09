# Spec Delta: dataset-import（Ultralytics NDJSON）

## ADDED Requirements

### Requirement: 导入 Ultralytics Platform NDJSON

系统 SHALL 接受 Ultralytics Platform 导出的 **NDJSON**（`.ndjson` / `.jsonl`；一行一条 JSON）导入数据集。文件 MUST 以 `type=dataset` 开头（含 `task`、`class_names`），其后为零条或多条 `type=image`。**任务类型 MUST 从文件首行 `task` 解析**，产品 UI MUST NOT 要求用户再选手动选择任务类型；API 对 NDJSON MUST NOT 强制 `profile`（若传入则 MUST 与文件 `task` 一致，否则拒绝）。

系统 MUST 支持：

| 文件 `task` | 注解键 | 工作区几何 |
|-------------|--------|------------|
| `detect` | `boxes`：`[cls, cx, cy, w, h]` | `rect` |
| `segment` | `segments`：`[cls, x1, y1, …]` | `polygon` |
| `obb` | `obb`：四角归一化 | `obb` |
| `pose` | `pose`：框 + 关键点 | `keypoint` |
| `classify` | `classification`：`[cls]`（可多标签） | `classification` |

类别按 `class_names` 数字键升序复用/新建并启用（空集替换启用顺序；非空合并启用）。每张图 MUST 有 `http(s)` `url`；下载后哈希去重，`library_visible=false`；按 `split` 写入成员。导入 MUST 为**异步后台任务**。目标可为新建或**已有（含非空）数据集**（非空追加）。解析/下载/几何非法 MUST 整次 failed。

#### Scenario: detect NDJSON 导入无需选手动类型

- **WHEN** 用户上传合法 detect 式 `.ndjson`（首行含 `task=detect`）并指定新建数据集名，未传任务类型
- **THEN** 系统入队后台任务，完成后按 `boxes` 写入 `rect` 标注与类别

#### Scenario: 后台任务可追踪

- **WHEN** 用户启动 NDJSON 导入
- **THEN** 存在关联 Job（导入记录含 `job_id`），任务终态反映成功或失败

#### Scenario: segment / obb / pose / classify

- **WHEN** 文件 `task` 分别为上述类型且注解键合法
- **THEN** 标注类型分别为 polygon / obb / keypoint / classification

#### Scenario: URL 下载失败

- **WHEN** 某图 `url` 失败
- **THEN** Job failed，不得 succeeded

#### Scenario: 追加到非空数据集

- **WHEN** 用户将 NDJSON 导入到已有成员的数据集
- **THEN** 新图加入成员；同哈希复用；已是成员则更新划分与标注；原有启用类别保留并合并本次类别

## MODIFIED Requirements

### Requirement: 导入 YOLO 数据集包

（zip 仍须显式选择任务类型。）产品导入入口 SHALL 另提供 Ultralytics NDJSON；NDJSON 路径不要求选手动类型。

#### Scenario: 导入方式可选 NDJSON

- **WHEN** 用户打开数据集导入
- **THEN** 可见 Ultralytics NDJSON 入口，可上传 `.ndjson`/`.jsonl`

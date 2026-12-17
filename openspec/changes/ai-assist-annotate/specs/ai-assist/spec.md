# Spec Delta

## Purpose

在数据集工作区标注台提供真实模型推理的 AI 辅助：智能点选、本图建议与批量预标；建议须显式采纳后才进入工作区标注。

## ADDED Requirements

### Requirement: 建议层与工作区分离
系统 SHALL 将 AI 产出存为「建议」，在用户显式接受前 MUST NOT 写入该成员工作区 `shapes`，也 MUST NOT 仅因产生建议而改写 `draft`/`in_review`/`ready`。拒绝建议 MUST 丢弃对应建议项且不改工作区。接受建议 MUST 将几何写入工作区 shapes（类型须属于数据集 `enabled_annotation_types`），并可用当前选中或映射得到的 `classId`。

#### Scenario: 建议未采纳不进工作区
- **WHEN** 本图建议或点选返回若干检测/分割结果
- **THEN** 画布可以建议形态展示，但 GET 工作区标注 shapes 不含这些未接受项

#### Scenario: 接受写入可编辑标注
- **WHEN** 用户接受一条建议且数据集启用对应几何类型
- **THEN** 该条成为工作区 shapes 中的普通几何，可继续拖改/删/改类

### Requirement: 智能点选
可编辑标注台 SHALL 提供「智能点选」工具。用户在图像上放置正点/负点（及可选框提示）后，系统 MUST 用真实分割模型（默认 SAM2 类 ONNX）生成建议轮廓或外接框。权重缺失或推理失败 MUST 返回可读错误且打日志，禁止静默空成功。

#### Scenario: 正点生成建议
- **WHEN** 用户选择智能点选并在目标上点一个正点
- **THEN** 出现一条建议几何（矩形或多边形，随输出模式与启用类型），等待接受或拒绝

#### Scenario: 权重不可用
- **WHEN** 分割权重文件未配置或不存在
- **THEN** 请求失败并提示需准备权重，不写入建议

### Requirement: 本图建议
可编辑标注台 SHALL 提供「本图建议」动作：对当前成员图像用真实检测模型（YOLO ONNX 或 Ultralytics `.pt`，由 `ASSIST_DETECT_WEIGHT_PATH` / 权重目录后缀选择）推理，返回多条建议。请求 MUST 携带 conf/iou（或使用服务端默认）。类别名与项目 classes 按名称匹配映射 `classId`；无法匹配时建议仍返回，接受前 MUST 要求用户选定类别或拒绝。

#### Scenario: 本图跑出建议框
- **WHEN** 用户在可编辑标注台对本图点「本图建议」且检测权重可用
- **THEN** 返回分页或整图建议列表（含 bbox/score/建议类名），画布叠建议层；完成后弹框提示条数（含无结果）

#### Scenario: 类名无法映射
- **WHEN** 检测类名不在本数据集启用 classes 中
- **THEN** 建议可见但接受时须先选项目类别，否则不得写入 shapes

### Requirement: 批量预标
项目成员（至少 annotator 与 owner）SHALL 能对数据集成员创建批量自动标注任务：范围 MUST 为显式条件（`unlabeled` 全部未处理、`all` 全部成员、`filtered` 与成员列表同一套筛选、或给定 `assetIds`），不得路径猜测，也 MUST NOT 静默跟 UI 筛选而不在弹窗中显式选择。`filtered` 的筛选字段 MUST 与 `GET …/datasets/{id}/assets` 对齐（含 `assignee`/`mine`、来源与抽帧、`frame_index` 区间、`ann_status`、AI 档、`class_id` 等 AND 联合）。纯 annotator（无 owner）在任意范围下 MUST 仅含分给自己的成员。张数默认不截断（省略 `maxAssets`）；用户可选「限制张数」时再传上限。系统 SHALL 入队异步任务，用真实检测模型逐张写自动标注。任务进度可查；完成后对应成员在标注台打开时可加载结果。只读版本快照 MUST 拒绝创建。

#### Scenario: 对未标注批量预标
- **WHEN** 用户选择范围「全部未处理」并提交批量自动标注且权重可用
- **THEN** 出现异步任务；完成后未标注成员可打开并看到自动标注层；任务结束弹框提示成功/失败统计

#### Scenario: 按当前筛选批量自动标注
- **WHEN** 用户在数据集图片页设置分配人/抽帧时间窗等筛选后，在批量弹窗显式选择「当前筛选」并提交
- **THEN** 入队任务仅覆盖与成员列表同一筛选命中的成员（服务端按筛选参数解析，禁止前端拼全量 id）

#### Scenario: 按勾选批量自动标注
- **WHEN** 用户勾选若干成员并在批量弹窗选择「已选」提交
- **THEN** 入队任务仅覆盖所传 `assetIds`（须为本集成员；纯 annotator 不得含未分给自己的）

#### Scenario: 批量预标任务可见张数进度
- **WHEN** 批量预标任务正在运行或已结束
- **THEN** 后台任务进度可见成功/失败张数与总数（如 `成功 12/40` 或 `失败 128/128`）；有失败时进度与详情 MUST 带可读错误摘要（`last_error` / `error_counts`），不得只显示失败数而无原因

#### Scenario: 批量预标任务可见数据集
- **WHEN** 用户查看 `assist_batch` 任务列表进度或详情
- **THEN** 任务显示名含数据集（如 `批量预标 · {数据集名}`）；进度文案与详情亦可看到 `dataset_name`；详情单独展示数据集字段

#### Scenario: 批量预标并发上限时保持排队
- **WHEN** 当前 `assist_batch` 的 `running` 数已达后台配置的同时运行上限（默认 10）
- **THEN** 新入队的批量预标任务状态为 `pending`（排队），不新增其它状态；有空位后再变为 `running`

#### Scenario: 批量预标可暂停并手动恢复剩余
- **WHEN** 用户对 running 的批量预标点「暂停」，或 worker 进程挂掉导致租约过期
- **THEN** status=paused（取消则为 cancelled 终态）；MUST NOT 自动续跑；用户点「恢复」后同一 job 跳过已写出建议的素材，继续剩余张

#### Scenario: 全部成员且不限制张数
- **WHEN** 用户选择范围「全部」、张数「不限制」并提交且数据集有成员
- **THEN** 入队任务覆盖该数据集全部成员（不因默认 40 张截断）；`maxAssets` 省略

#### Scenario: 版本只读拒绝
- **WHEN** 用户在按版本打开的只读标注台尝试批量预标或本图建议
- **THEN** 拒绝操作

### Requirement: 真实推理与可观测失败
AI 辅助 MUST 使用真实模型推理（ONNX、Ultralytics `.pt` 或同等本地引擎），禁止以假随机框冒充成功。执行期间 MUST 遵守「DB 会话不绑长 IO」：读元数据后归还连接再读盘/推理。失败 MUST 记结构化日志（含 dataset_id/asset_id/job_id 等），并向用户展示可读错误。

#### Scenario: 推理异常可排查
- **WHEN** 检测/分割会话抛错
- **THEN** API 或任务状态为失败，服务端日志含异常栈，前端可见失败原因摘要

### Requirement: 标注台入口与只读限制
可编辑工作区标注台 SHALL 提供智能点选、本图建议、批量预标入口。按版本打开的只读快照 MUST 隐藏或禁用上述入口。接受后的几何 MUST 通过与人工标注相同的类型与类别校验。

#### Scenario: 可编辑台可见入口
- **WHEN** 用户打开数据集工作区标注台且未锁只读
- **THEN** 可见智能点选、本图建议与批量预标入口

#### Scenario: 只读快照无 AI 入口
- **WHEN** 用户按已发版本打开只读标注
- **THEN** 不可发起智能点选、本图建议或批量预标

### Requirement: 数据集详情可发起批量预标
具有写权限的成员 SHALL 能在数据集详情页发起与标注台相同契约的批量自动标注（同一 `POST …/assist/batch`：范围含全部未处理/全部/当前筛选/已选、模型、可选 prompt、张数不限制/限制），无需进入标注台。完成后自动标注仍须在标注台显式接受才写入工作区 shapes。产品弹窗 MUST 显式展示范围档位；「当前筛选」须展示与列表一致的条件摘要。

#### Scenario: 详情页入队批量预标
- **WHEN** 用户在数据集详情点击「批量自动标注」并提交合法参数且权重可用
- **THEN** 入队 `assist_batch` 任务；与从标注台发起行为一致

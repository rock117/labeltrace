## ADDED Requirements

### Requirement: 创建推测 Run
项目成员（至少 annotator 与 owner）SHALL 能选择 `ready` 模型创建推测 Run。创建时 MUST 提供非空展示名称（写入 `name`）。并声明输入：`input_kind` 为 `library` | `dataset` | `assets`，且 `input_ref` 含对应显式 id（`library_id` / `dataset_id` / `asset_ids`）。缺字段或 id 不属于本项目时 MUST 4xx。系统 SHALL 入队异步任务。新建页 SHALL 提供执行器选择（`mock` | `local` | `external`），并按所选执行器展示对应设置：mock 为最多张数；local 为置信度、重叠阈值、输入尺寸、最多张数（且仅 `.pt`/`.pth`）；external 为上述阈值加可选服务地址。这些设置 MUST 冻结进该 Run 的 `config`。可创建推测的成员均可选择执行器。

#### Scenario: 对素材库 mock 推测
- **WHEN** 用户以某 ready 模型、`input_kind=library` 与合法 `library_id` 创建推测且执行器为 mock
- **THEN** Run 进入执行并在完成后可查询结果

#### Scenario: 拒绝模糊输入
- **WHEN** 请求未提供 input_kind 或对应 ref id
- **THEN** 拒绝创建且不入队

### Requirement: 推测执行器可插拔
领域推测 MUST 仅依赖 InferExecutor 抽象；P0 MUST 提供 `mock`（对 image/frame 生成假检测框，类别取自模型冻结 classes；无 classes 时用占位类名）。视频等不可推测类型 MUST 跳过。`local` / `external` 未实现时选用 MUST 明确失败。

#### Scenario: mock 写入预测项
- **WHEN** mock 推测处理完一批素材
- **THEN** 为每张处理成功的 image/frame 写入 prediction item（含 shapes）

### Requirement: 推测结果只读展示
系统 SHALL 分页列出某 Run 的 prediction items（`limit`/`offset`/`total`）。产品 UI 侧栏「推测」SHALL 为分组：**推测列表**（`/infer`，任务表，不含新建表单）与**新建推测**（`/infer/new`）。点列表行进入 `/infer/:id` 整页只读结果（缩略图与检测摘要）。列表 SHALL 提供「查看设置」：弹框展示该 Run 创建时冻结的名称、模型、执行器、输入与 `config`，且不离开列表。MUST NOT 因查看结果或设置而修改数据集工作标注或版本快照。

推测完成时 SHALL 把任务级统计写入该 Run 的 `result_summary`（至少：处理张数、跳过、检测框总数、有框图、空图、平均置信度）。按 YOLO 类别 MUST 含：框数、出现图数、均/最低/最高置信度。当 `input_kind=dataset` 且对应成员有工作区检测框标注时，SHALL 按 IoU≥0.5 同类匹配计算每类与总体的精确率、召回率、F1（及 TP/FP/FN）；素材库等无真值输入 MUST 不编造这些指标。结果页 MUST 用表格展示按类汇总，不得靠前端拉全部分页再自行汇总。

#### Scenario: 从列表查看推测设置
- **WHEN** 用户在推测列表点某条的「查看设置」
- **THEN** 弹框展示该 Run 冻结的名称、模型、执行器、输入与参数，且仍停留在列表

#### Scenario: 浏览结果页
- **WHEN** 用户在推测列表点开已成功的 Run
- **THEN** 进入该 Run 结果页，可见任务统计与按类别汇总表，并可分页查看各素材缩略图与框数/类别摘要，且工作区标注未被改写

#### Scenario: 导出推测结果
- **WHEN** 用户在已成功的推测结果页导出
- **THEN** 下载 CSV（含总体、按类别指标、逐框明细），且不改工作区标注

#### Scenario: 单图预测详情
- **WHEN** 用户在结果网格中点开一张图
- **THEN** 展示原图叠加检测框，并列每框的类别、置信度与像素 bbox

#### Scenario: 侧栏推测子菜单
- **WHEN** 用户打开已选项目的工作区
- **THEN** 侧栏「推测」分组下可见「推测列表」与「新建推测」

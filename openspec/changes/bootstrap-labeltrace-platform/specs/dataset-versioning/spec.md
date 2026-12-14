# Spec Delta

## Purpose

提供数据集不可变版本：冻结素材引用、标注、类别与划分，支持相对父版本的变更摘要，以及按版本导出 YOLO 包。

## ADDED Requirements

### Requirement: 发布不可变版本
系统 MUST 能将数据集当前工作区（成员引用、划分、类别名、工作标注）发布为只读版本；发布后不得修改该版本快照内容。发版 MUST 支持划分策略：`random`（按比例随机）或 `preserve`（保留工作区已有 train|val|test）。

#### Scenario: 成功发版（随机划分）
- **GIVEN** 数据集至少有一名成员，且每一名成员的工作标注状态均为 `ready`
- **WHEN** 用户对数据集发布版本并指定版本名与 train/val/test 比例（及可选随机种子），划分方式为随机
- **THEN** 系统按比例随机为成员写入划分，创建只读版本，快照包含当时的类别、成员、划分与标注

#### Scenario: 成功发版（保留工作区划分）
- **GIVEN** 工作区每名成员的 `split` 已是 `train`|`val`|`test`（如 YOLO 导入/服务器加载）
- **WHEN** 用户发版并选择保留工作区已有划分
- **THEN** 系统不改写成员划分，快照沿用当时划分；版本元数据记录 `mode=preserve` 与各划分张数（及由张数推导的比例）；seed 可为空

#### Scenario: 保留划分时仍有未划分成员
- **GIVEN** 至少一名成员 `split` 不是 train|val|test（如 `unassigned`）
- **WHEN** 用户选择保留工作区划分发版
- **THEN** 系统拒绝并说明未划分成员数量（或等价信息）

### Requirement: 发版时按比例随机划分
在划分方式为 `random` 时，发版 MUST 接受 train/val/test 比例（三者之和为 1，允许浮点误差），并按该比例对当前工作区全体成员做随机划分；可选提供随机种子以保证可复现。划分结果 MUST 写入工作区成员字段并冻结进版本快照。工作区日常标注流程不要求用户手动选择划分。产品 UI 发版表单 MUST 可切换「随机」与「保留已有」。

#### Scenario: 按默认比例随机划分
- **WHEN** 用户发版并指定比例 0.7 / 0.2 / 0.1（train/val/test）
- **THEN** 快照中各成员带有 train|val|test，数量大致符合该比例，且无 `unassigned`；版本元数据保留该次比例、seed 与各划分张数，产品 UI 可展示

#### Scenario: 版本列表展示划分参数
- **WHEN** 用户查看已发版本列表
- **THEN** 能看到该版发版时的 train/val/test 比例（或张数）与 seed（若有）

#### Scenario: 固定种子可复现
- **GIVEN** 同一工作区成员集合
- **WHEN** 用户使用相同比例与相同随机种子连续发两版（中间未改成员）
- **THEN** 两次快照中各 asset 的划分一致

#### Scenario: 禁止改写已发布版本
- **WHEN** 客户端尝试修改已发布版本中的标注快照
- **THEN** 系统拒绝该请求

### Requirement: 未就绪不得发版
系统 MUST 拒绝在「成员未全部就绪」时发版。判定：数据集须至少有一名成员；工作区 MUST 至少有一个类别；每一名成员 MUST 存在对应工作标注且 `status = ready`（`in_review`、`rejected`、无标注记录或空成员集均不可发版）。发版 **只认** `ready`。快照中每条几何的 `classId` MUST 属于发版时的类别集合。`ready` 且 shapes 为空（无目标）SHALL 允许发版；不得将「无标注记录」与「空就绪负样本」同等对待。

#### Scenario: 无类别时发版失败
- **WHEN** 数据集启用的类别列表为空
- **THEN** 系统拒绝发版

#### Scenario: 仍有未就绪成员时发版失败
- **GIVEN** 数据集有成员，其中至少一名标注状态不是 `ready`（含 in_review、rejected 或尚无标注记录）
- **WHEN** 用户尝试发布版本
- **THEN** 系统拒绝发版并说明尚有未就绪成员数量（或等价信息）

#### Scenario: 无成员时发版失败
- **WHEN** 用户对空数据集（无成员）尝试发版
- **THEN** 系统拒绝发版

### Requirement: 项目级版本列表与按数据集过滤
产品 UI SHALL 在「版本」页默认列出**当前项目内全部数据集**的已发版本（按发版时间倒序），列表至少展示：版本名、所属数据集、训练集/验证集/测试集张数（取发版快照划分 counts；无则「—」）、发版时间、发版人（用户名优先）、备注。列表不必单独再显示合计成员数（可由三分量相加）。SHALL 提供按数据集过滤（含「全部数据集」）；过滤条件可反映在 URL（如 `?dataset=`）。侧栏「版本」SHALL 为分组子菜单：**版本列表**（`/versions`）与**发布版本**（`/versions/publish`，负责人可用）。发版入口仅在侧栏（及发布页本身），版本列表 MUST NOT 再放「发布版本」按钮。负责人在发布页选择目标数据集；若带 `?dataset=` 则默认选中该集；用户在发布页切换目标数据集时 MUST 回写 URL 中的 `dataset` query。MUST NOT 仅依赖进入页面前工作区已选中的数据集。后端 SHALL 提供项目级列表接口（可按 `dataset_id` 过滤；**MUST 分页** `limit`/`offset`/`total`），版本响应含 `created_by_username` 与 `dataset_name`；数据集下版本列表同样分页。产品 UI MUST 按页浏览，不得一次拉满。

#### Scenario: 打开版本页看全项目版本
- **WHEN** 用户打开版本页且未指定数据集过滤
- **THEN** 列表包含该项目下各数据集的已发版本，并显示发版时间与发版人；列表页不提供发版按钮，侧栏仍有「发布版本」

#### Scenario: 按数据集过滤
- **WHEN** 用户在版本列表从「全部」切换到数据集 B（或从数据集页带着 `?dataset=B` 进入）
- **THEN** 列表仅含 B 的版本；用户从侧栏打开「发布版本」并带 `?dataset=B` 时默认选中 B

#### Scenario: 发布页切换数据集回写 URL
- **WHEN** 用户在「发布版本」页将目标数据集从 A 改为 B
- **THEN** 地址栏 `?dataset=` 更新为 B

#### Scenario: 从全部视图发版
- **WHEN** 用户打开「发布版本」页且未预选数据集
- **THEN** 可在表单内选择任一数据集后发布；成功后进入该数据集的版本列表以便看到新版本

#### Scenario: 侧栏版本子菜单
- **WHEN** 用户打开已选项目的工作区
- **THEN** 侧栏「版本」分组下可见「版本列表」与「发布版本」

#### Scenario: 进入版本详情
- **WHEN** 用户在列表中点击某一版本
- **THEN** 进入该版本详情页（含发版元数据、导出、应用到工作区、查看快照入口）

### Requirement: 只读浏览已发版本
系统 SHALL 支持按版本标识打开该版本快照进行只读浏览（成员列表与当时标注）；浏览 MUST NOT 修改该版本或当前工作区标注。工作区标注台与版本浏览 MUST 在产品上可区分（如路由/徽章标明「工作区·可编辑」与「版本·只读」）。版本详情页与「查看快照」标注台均为打开已发版本的入口。`GET .../manifest` MUST 分页（`limit`/`offset`/`total`，可选 `ann_status`），标注台胶片按页加载，不得一次下发全部条目。

#### Scenario: 打开版本快照
- **WHEN** 用户打开已发布版本 `v1.0` 的浏览视图
- **THEN** 系统展示该版本快照中的成员与标注，且界面标明只读，不可保存/提交到该版本

#### Scenario: 版本快照胶片分页
- **WHEN** 版本条目超过一页
- **THEN** 标注台只加载当前页条目并提供翻页；响应含 `total` 与 `status_counts`

#### Scenario: 版本浏览不改工作区
- **GIVEN** 用户正在只读浏览版本 `v1.0`
- **WHEN** 其后打开同一数据集的工作区标注台（未执行应用到工作区）
- **THEN** 工作区仍为当前实时标注，不受版本浏览影响

### Requirement: 版本合并应用到工作区
系统 SHALL 支持将某已发版本快照**合并**到其所属数据集的工作区（产品文案可用「应用到工作区」）。合并规则：
- 快照中的素材若已是工作区成员：覆盖该 `(dataset, asset)` 的工作标注（含 shapes；状态按审核模式落到 `ready` 或 `in_review` 以便继续编辑/审核）；
- 若尚不是成员：加入成员（沿用快照中的 split，缺省则为 `unassigned`）并写入对应工作标注；
- 仅存在于工作区、不在该快照中的成员：MUST 保留不动；
- MUST NOT 修改该版本快照本身。

#### Scenario: 同图覆盖标注
- **GIVEN** 工作区与版本 `v1.0` 均含素材 X，且工作区标注与快照不同
- **WHEN** 用户将 `v1.0` 应用到工作区
- **THEN** 素材 X 的工作标注变为快照中的 shapes，状态为交本张目标态（非 draft），且 `v1.0` 快照不变

#### Scenario: 快照多出的图加入工作区
- **GIVEN** 版本 `v1.0` 含素材 Y，工作区当前不是成员
- **WHEN** 用户将 `v1.0` 应用到工作区
- **THEN** Y 成为工作区成员并带有快照中的标注

#### Scenario: 工作区多出的图保留
- **GIVEN** 工作区含素材 Z，版本 `v1.0` 不含 Z
- **WHEN** 用户将 `v1.0` 应用到工作区
- **THEN** Z 仍为工作区成员，其标注不被该操作清除

### Requirement: 父版本与变更摘要
系统 SHALL 允许新版本指定父版本，并 MUST 提供相对父版本的变更摘要（至少包含新增成员、移除成员、标注变更的计数或等价信息）。

#### Scenario: 相对父版本的摘要
- **WHEN** 用户基于父版本 `v1.2` 发布 `v1.3`，且工作区相对父版有增删与改标
- **THEN** 版本详情中可获得相对 `v1.2` 的变更摘要

### Requirement: 工作区与版本分离
发版后对工作区成员或标注的修改 MUST NOT 改变已发布版本的快照内容。

#### Scenario: 发版后改标不影响旧版
- **WHEN** 版本 `v1.3` 已发布，随后用户修改工作区中某素材的标注
- **THEN** 再次读取 `v1.3` 快照时仍为发版当时的标注

#### Scenario: 发版后追加成员再发新版
- **GIVEN** 数据集已发布版本 `v1.0`
- **WHEN** 用户向工作区追加新素材成员、完成标注后，以 `v1.0` 为父版本发布 `v1.1`
- **THEN** 系统创建只读版本 `v1.1`，其快照包含新增成员与最新标注，且 `v1.0` 快照内容保持不变
- **AND** `v1.1` 相对 `v1.0` 的变更摘要能反映成员新增（或等价信息）

### Requirement: 按版本导出 YOLO（选任务类型）
系统 SHALL 支持按指定版本导出 YOLO 训练包；导出前 MUST 选择任务类型之一：`detect`（`rect`）、`segment`（`polygon`）、`obb`、`pose`（`keypoint`）、`classify`（`classification`）。每次导出只序列化该任务类型对应的 shape 类型；其它类型忽略。笔刷 `mask` 本阶段不进入 YOLO 任务类型。导出内容 MUST 与该版本快照一致。导出为异步任务（经 JobBackend），产物按任务类型分 key 写入 BlobStore，完成后可下载 zip。产品 UI SHALL 提供任务类型选择（默认 `detect`）。

包结构：
- **detect / segment / obb / pose**：`train|val|test/{images,labels}/` + 根目录 `data.yaml`；无对应标注时仍写空 `.txt`（负样本，classify 除外）。
- **classify**：ImageFolder 式 `train|val|test/{className}/images`；无分类标签的图放入 `_unlabeled`。
- 包内文件名 MUST **重新生成**：stem = `{asset_id 去横线前 8 位}_{原文件名安全化}`（仅 `[A-Za-z0-9._-]`，过长截断；冲突再追加 asset_id 片段）。

#### Scenario: 导出与快照一致
- **WHEN** 用户以 detect 任务类型导出版本 `v1.3`
- **THEN** 导出包中的类别名、划分与检测框标注与 `v1.3` 快照一致，且不依赖之后的工作区变更

#### Scenario: 分割任务类型只含多边形
- **WHEN** 快照中同图既有 rect 又有 polygon，用户选择 segment 导出
- **THEN** labels 仅含多边形归一化点列，不含检测框

#### Scenario: 包内文件名唯一且可配对
- **WHEN** 版本中存在多张同名帧（如均叫 `frame_000054.jpg`）
- **THEN** 包内 images 与 labels 使用上述规则生成的不同 stem，且每张图有同 stem 的 label 文件（classify 任务类型除外）

#### Scenario: 非库可见成员仍可导出
- **WHEN** 版本快照含 `library_visible=false` 的成员（如未来导入图）
- **THEN** 仍按快照 content_hash / storage 取图并写入导出包，不依赖素材库目录可见性

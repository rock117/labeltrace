# Spec Delta

## Purpose

提供按数据集隔离的标注工作区；支持检测框、多边形、笔刷 mask、关键点、旋转框与整图分类。载荷用带 `type` 的 shape 项，按数据集启用集校验。YOLO 导入/导出按剖面分别处理：导出含 detect/segment/obb/pose/classify；导入含 detect/segment/obb/pose（classify / mask 另阶段）。

## ADDED Requirements

### Requirement: 标注绑定数据集与素材
系统 SHALL 对每个 `(dataset, asset)` 至多保存一份工作标注；对非数据集成员的素材，MUST 拒绝写入标注。写入时 MUST 满足任务分配规则：`owner` 可标注任意成员；仅有 `annotator` 角色时 MUST 为该成员的 `assignee`；未分配成员对非 `owner` MUST 拒绝。

#### Scenario: 为成员保存框
- **WHEN** 用户为已是数据集成员、且有权标注的素材保存检测框
- **THEN** 系统将该几何与类别持久化到该数据集与该素材下

#### Scenario: 拒绝非成员标注
- **WHEN** 用户尝试为未加入该数据集的素材保存标注
- **THEN** 系统拒绝该请求

#### Scenario: 拒绝标注他人名下成员
- **WHEN** 仅有 annotator 角色的用户对分给其他用户的成员写入标注
- **THEN** 系统拒绝

### Requirement: 跨数据集隔离
同一素材在不同数据集中的标注 SHALL 相互独立；更新其一 MUST NOT 改变另一份。

#### Scenario: 独立标注
- **WHEN** 素材 X 在数据集 A 与数据集 B 中分别有不同检测框
- **THEN** 读取 A 得到 A 的框，读取 B 得到 B 的框

### Requirement: 多类型标注载荷
工作标注 SHALL 支持以下已注册类型（绝对像素坐标，容器 `format` 兼容 `xyxy_abs`）；每条 MUST 含 `type` 与（除空提交外）属于本数据集启用词表的 `classId`：

| type | 载荷要点 |
|------|----------|
| `rect` | `bbox: [x1,y1,x2,y2]` |
| `polygon` | `points: [[x,y],…]`（≥3） |
| `obb` | `cx,cy,w,h` 与 `angle`（度） |
| `keypoint` | `points: [{x,y,v?}]`，`v` 可选 0/1/2 |
| `mask` | `strokes: [{points:[[x,y],…], width}]`（笔刷；位图 Blob 另阶段） |
| `classification` | 仅 `classId`（整图；可多条表示多标签） |

保存时每条 `type` MUST 属于该数据集 `enabled_annotation_types`，且服务端已注册校验器。

#### Scenario: 框的读写一致
- **WHEN** 客户端保存一组检测框后再次加载该标注
- **THEN** 返回的 `classId` 与几何与保存时一致

#### Scenario: 多边形读写一致
- **WHEN** 客户端保存 `type=polygon` 且数据集已启用 polygon
- **THEN** 再次加载得到相同 `points` 与 `classId`

#### Scenario: 拒绝未知类别
- **WHEN** 客户端提交的 `classId` 不属于该数据集
- **THEN** 系统拒绝该请求

#### Scenario: 接受已启用的注册类型
- **WHEN** 客户端向已启用对应类型的数据集提交合法 shapes
- **THEN** 系统成功保存

#### Scenario: 拒绝未启用的类型
- **WHEN** 客户端提交 `type=polygon` 但数据集未启用 polygon
- **THEN** 系统拒绝该请求并说明原因

### Requirement: 标注台多工具交互
产品 UI SHALL 仅展示「已实现 ∩ 数据集已启用」的工具；支持快捷键切换工具、绘制过程中 Esc 取消；多边形至少 3 点后可通过点回起点、Enter 或「完成」按钮闭合；分类工具通过点选类别增删整图标签而非画布拖拽。交互应尽量减少多余点击（对齐常见标注产品如 Roboflow 的工具条 + 快捷键习惯）。

### Requirement: 标注画完后可编辑
工作区标注台（可编辑）对已绘制几何 SHALL 支持选中后二次编辑，避免只能删了重画：
- **检测框 / OBB**：拖移与变换把手（OBB 可旋转）
- **多边形**：选中后可整体拖移；可拖动顶点；双击顶点或对选中顶点按 Delete 删除该顶点（少于 3 点则删除整条）
- **关键点**：可拖动单点；双击或对选中点按 Delete 删除该点（无点则删除整组）
- **笔刷**：工具条提供画笔/橡皮与粗细；橡皮涂抹命中的 stroke 被移除
- **改类 / 删除**：侧栏点选与画布选中联动；有选中几何时点类别即改其 `classId`；侧栏每条可删，Delete 删选中（无选中则删末条）

#### Scenario: 调整多边形顶点
- **WHEN** 用户选中多边形并拖动某一顶点
- **THEN** 该顶点坐标更新并进入可撤销历史，其它顶点保持

#### Scenario: 橡皮去除笔刷笔画
- **WHEN** 用户在笔刷橡皮模式下涂过某条 mask stroke
- **THEN** 该 stroke 从标注中移除；若该 mask 无剩余 stroke 则整条移除

#### Scenario: 侧栏改选中类别
- **GIVEN** 画布上选中一条非分类几何
- **WHEN** 用户点击侧栏另一类别
- **THEN** 该几何的 `classId` 更新为所选类别

### Requirement: 标注台效率交互（非智能）
工作区标注台（可编辑）SHALL 提供下列效率能力（不做模型辅助）：
- **视图**：Ctrl/⌘ + 滚轮缩放（相对指针；裸滚轮不缩放）、空格或鼠标中键拖动画布平移；快捷键复位视图（如 `0`）
- **撤销/重做**：对本图 shapes 的编辑历史（至少支持常见快捷键 Ctrl/Cmd+Z 与 Ctrl/Cmd+Y 或 Shift+Z）；切图时清空该历史
- **复制/粘贴**：复制当前选中（或末条）几何标注，粘贴到本图（可轻微偏移）；剪贴板可跨成员图粘贴；不含整图分类项
- **连刷快捷键**：上一张/下一张（筛选内）、跳到下一张未标注、删除选中/末条、数字键切类别（有选中几何时同时改其 classId）

#### Scenario: 缩放后仍按图像坐标落框
- **WHEN** 用户放大画布后拖出检测框
- **THEN** 保存的 bbox 仍为图像绝对像素坐标，与未缩放时语义一致

#### Scenario: 撤销误操作
- **WHEN** 用户在可编辑标注台误删一框后按撤销
- **THEN** 该框恢复；再重做可再次移除

#### Scenario: 跨图粘贴
- **WHEN** 用户在图 A 复制一框后翻到图 B 粘贴
- **THEN** 图 B 新增一条等价几何（允许偏移），类别与类型保持

### Requirement: 标注状态
系统 SHALL 至少支持工作标注状态 `draft` 与 `submitted`。产品主路径：用户在工作区标注台**切换成员或离开标注台**时，若当前图有未保存改动，SHALL 自动写入为 `submitted`（离开本张即视为标完，无需每张再点提交）。用户仍可显式「仅存草稿」写入 `draft`，或「提交本张」留在当前图。

#### Scenario: 提交标注
- **WHEN** 用户将标注标记为 `submitted`
- **THEN** 后续读取显示状态为 `submitted`

#### Scenario: 切图即视为本张提交
- **WHEN** 用户在工作区标注台修改了当前图的框，并切换到另一张成员
- **THEN** 系统在离开当前图前将改动保存为 `submitted`，再加载下一张

#### Scenario: 仅存草稿
- **WHEN** 用户显式选择仅存草稿
- **THEN** 当前改动保存为 `draft`（可用于中途停手，不算发版就绪）

### Requirement: 未标注与无目标（负样本）区分
系统 MUST 区分「尚未处理」与「已确认无检测目标」：
- **未标注**：该成员尚无工作标注记录（或等价：无有效标注且未提交）；表示标注员尚未完成处理，MUST NOT 视为训练用负样本。
- **无目标 / null**：存在工作标注且 `status = submitted`，且 shapes 中无几何项（空框列表）；表示人工确认本图无可标对象，MAY 作为检测任务负样本进入发版快照与导出。
系统 SHALL 允许将空 shapes 提交为 `submitted`（显式无目标）。产品 UI SHOULD 在进度/胶片条上将「已提交且无框」与「已提交且有框」可区分展示（例如「无目标」），且 MUST NOT 把未标注与无目标混为同一状态。

#### Scenario: 空提交表示无目标
- **WHEN** 用户对某成员提交 `submitted` 且 shapes 不含任何检测框
- **THEN** 该成员视为已处理的无目标样本（null），计数上属于已提交而非未标注

#### Scenario: 未标注不得当作负样本
- **WHEN** 某成员尚无工作标注记录
- **THEN** 其状态为未标注；发版条件仍视为未完成；语义上 MUST NOT 等同于已确认无目标

#### Scenario: 有框则不是未标注
- **WHEN** 某成员工作标注中已有几何项（无论 draft 或 submitted）
- **THEN** 进度与筛选不得将其列为未标注

### Requirement: 标注进度可见
工作区标注台 SHALL 展示当前数据集成员的标注进度（至少：已提交、草稿、未标注数量与总成员数）；成员列表（胶片条）MUST 能区分已提交 / 草稿 / 未标注，并 SHALL 支持按状态筛选列表，以及跳转到下一张未标注成员。已提交且无框的成员 SHOULD 显示为无目标（或等价文案），以免与有框图混淆。

#### Scenario: 看到已标注进度
- **WHEN** 用户打开含若干成员的数据集工作区标注台
- **THEN** 界面显示已提交 / 草稿 / 未标注数量（或等价进度信息）

#### Scenario: 只看未标注
- **WHEN** 用户将胶片条筛选为「未标注」
- **THEN** 列表仅显示尚无有效标注的成员（无标注记录且无框）；已有框或 draft/submitted 的成员 MUST NOT 出现在「未标注」中

#### Scenario: 打开图片时状态与库一致
- **WHEN** 用户打开某成员且库中已有工作标注（含 shapes）
- **THEN** 前端成员状态与该标注一致（至少不再显示为未标注）

#### Scenario: 跳到下一张未标注
- **WHEN** 用户触发「下一张未标注」且后方仍有未标注成员
- **THEN** 标注台打开该成员

#### Scenario: 上一张下一张遵循当前筛选
- **WHEN** 用户将胶片筛选为「未标注」（或草稿/已提交）并点击上一张/下一张
- **THEN** 导航仅在该筛选结果内移动，而不是按全库成员序号相邻跳转；到筛选首尾时不可再翻

#### Scenario: 一键提交全部草稿
- **WHEN** 用户在工作区标注台触发「提交全部草稿」
- **THEN** 该数据集中所有 `draft` 工作标注变为 `submitted`（shapes 不变）；尚无标注记录的成员不受影响

### Requirement: 批量提交草稿
系统 SHALL 支持将数据集工作区内所有 `draft` 标注一次性升为 `submitted`（不修改 shapes）；无标注记录的成员 MUST NOT 被凭空创建为空提交。产品 UI SHALL 提供「提交全部草稿」入口。

#### Scenario: 一键提交全部草稿
- **WHEN** 用户在标注台触发提交全部草稿，且存在若干 draft 标注
- **THEN** 这些记录状态变为 `submitted`，已提交进度相应增加

### Requirement: 工作区与版本浏览分离
默认标注台绑定**数据集工作区**（实时可编辑）。按版本打开时 MUST 进入只读快照模式，展示该版本冻结的 shapes，不得写入工作区标注接口或改写版本快照。

#### Scenario: 工作区可编辑
- **WHEN** 用户从数据集进入标注台（未指定版本）
- **THEN** 可保存/提交工作标注，顶栏或等价位置标明工作区

#### Scenario: 版本模式只读
- **WHEN** 用户从版本列表打开某版本浏览
- **THEN** 画布与列表展示该版本快照标注，保存/提交入口不可用（或不可写）

### Requirement: 标注台切换数据集
工作区标注台 SHALL 提供本项目数据集切换入口（如下拉）。切换 MUST 更新客户端持久化 `labeltrace.project.dataset`（写入新 `id`/`name`；换 id 时 MUST 清空其 `assetId`/`versionId` 子树，与归属嵌套一致）。版本只读模式下 MUST NOT 用该入口改写版本上下文。尚无数据集上下文时，用户 SHALL 能在标注台本页从列表中选择进入，不必先经数据集页。

#### Scenario: 下拉切换数据集并持久化
- **WHEN** 用户在工作区标注台选择另一数据集
- **THEN** 标注台绑定到新数据集；`labeltrace.project.dataset` 更新为该集的 id/name，且原子树已清空

#### Scenario: 无选中时在标注台选择数据集
- **WHEN** 用户打开标注台且尚无 dataset 上下文，项目内已有数据集
- **THEN** 可在本页下拉选择数据集进入工作区标注

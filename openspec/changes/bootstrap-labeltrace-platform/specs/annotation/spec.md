# Spec Delta

## Purpose

提供按数据集隔离的标注工作区；支持检测框、多边形、笔刷 mask、关键点、旋转框与整图分类。载荷用带 `type` 的 shape 项，按数据集启用集校验。YOLO 导入/导出按任务类型分别处理：导出含 detect/segment/obb/pose/classify；导入含 detect/segment/obb/pose/classify（mask 另阶段）。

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

#### Scenario: 负责人在标注台按分配人查看
- **WHEN** 项目 owner 打开工作区标注台，选择「全部」并选定某一分配人（或从数据集图片页带 `?assignee=` 深链进入）
- **THEN** 胶片仅列出分给该用户的成员；界面 MUST 能辨认当前筛选的分配人，且当前图 MUST 展示其分配人用户名（未分配则标明未分配）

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
产品 UI SHALL 仅展示「已实现 ∩ 数据集已启用」的工具；支持快捷键切换工具、绘制过程中 Esc 取消；多边形至少 3 点后可通过点回起点、Enter 或「完成」按钮闭合；**关键点** SHALL 采用「依次落点 → Enter /「完成」提交为一组」的草稿交互（对齐常见 pose 标注习惯），未提交前 Esc 或取消可丢弃草稿；分类工具通过点选类别增删整图标签而非画布拖拽。交互应尽量减少多余点击（对齐常见标注产品如 Roboflow 的工具条 + 快捷键习惯）。

**旋转框（OBB）绘制**：SHALL 采用「两点定长轴 + 再定宽度」——沿物体主方向拖出轴线并松手锁定角度与长度，再移动指针设定垂直宽度，单击或 Enter 确认写入 `cx,cy,w,h,angle`；Esc 取消进行中的草稿。不得要求用户先画轴对齐矩形再拧角度作为唯一画法。

#### Scenario: OBB 沿斜长物一次贴合
- **WHEN** 用户选择 OBB 工具，沿斜放长条物体拖出长轴后松手，再移动鼠标调整宽度并单击确认
- **THEN** 得到带正确 `angle` 的旋转框，无需先画水平矩形再旋转套准

#### Scenario: OBB 绘制可取消
- **WHEN** 用户在定轴或定宽过程中按 Esc（或点取消）
- **THEN** 不写入新 shape，画布恢复空闲

#### Scenario: 关键点依次落点后提交
- **WHEN** 用户选择关键点工具，在画布上依次单击多个位置后按 Enter（或点「完成」）
- **THEN** 写入一条 `type=keypoint` 的 shape，`points` 为本次草稿中的点序；随后可再开一组新草稿

#### Scenario: 关键点草稿可取消
- **WHEN** 用户在关键点草稿未提交时按 Esc（或点取消）
- **THEN** 不写入新 shape，草稿清空

### Requirement: 标注画完后可编辑
工作区标注台（可编辑）对已绘制几何 SHALL 支持选中后二次编辑，避免只能删了重画：
- **检测框 / OBB**：拖移与变换把手（OBB 可旋转）；选中 OBB 时 MAY 用 Shift+滚轮微调角度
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
工作区标注台（可编辑）SHALL 提供下列效率能力（几何编辑效率；AI 辅助见 `ai-assist-annotate`）：
- **视图**：Ctrl/⌘ + 滚轮缩放（相对指针；裸滚轮不缩放）、空格或鼠标中键拖动画布平移；快捷键复位视图（默认 `0`，可改）
- **撤销/重做**：对本图 shapes 的编辑历史（默认 Ctrl/Cmd+Z 与 Ctrl/Cmd+Y 或 Shift+Z，可改）；切图时清空该历史
- **复制/粘贴**：复制当前选中（或末条）几何标注，粘贴到本图（可轻微偏移）；剪贴板可跨成员图粘贴；不含整图分类项
- **连刷快捷键**：上一张/下一张（筛选内）、跳到下一张未标注、删除选中/末条、数字键切类别（有选中几何时同时改其 classId）
- **快捷键面板**：SHALL 提供本页可打开的快捷键列表（查看默认与当前绑定）；可改动作的键位 MUST 可在面板内重绑并持久化到本机设备偏好（`labeltrace.annotateShortcuts`），不得写入项目工作区；空格平移、Esc 取消、Enter 闭合、数字键 1–9 选类别等系统固定键 MUST NOT 被占用为可改绑定；冲突时 MUST 拒绝并提示；SHALL 提供恢复默认

#### Scenario: 缩放后仍按图像坐标落框
- **WHEN** 用户放大画布后拖出检测框
- **THEN** 保存的 bbox 仍为图像绝对像素坐标，与未缩放时语义一致

#### Scenario: 撤销误操作
- **WHEN** 用户在可编辑标注台误删一框后按撤销
- **THEN** 该框恢复；再重做可再次移除

#### Scenario: 跨图粘贴
- **WHEN** 用户在图 A 复制一框后翻到图 B 粘贴
- **THEN** 图 B 新增一条等价几何（允许偏移），类别与类型保持

#### Scenario: 查看并修改快捷键
- **WHEN** 用户在标注台打开快捷键面板并为一可改动作绑定未被占用的新键
- **THEN** 该动作立即按新键生效，且刷新后仍保留；系统固定键或已被其它动作占用的键被拒绝且不写入

#### Scenario: 恢复默认快捷键
- **WHEN** 用户在快捷键面板选择恢复默认
- **THEN** 所有可改动作回到产品默认绑定，本机覆盖被清除

### Requirement: 采纳自动标注须绑定已有类别
产品 UI 用语为 **自动标注**（与手动画的工作区标注并列）；须显式接受后才写入工作区。产品 UI / API 采纳自动标注时，每条结果的 `classId` MUST 属于当前数据集启用词表。若模型只给出未入库的类名（如 `yb`）且无法精确（或安全模糊）映射到词表，MUST 拒绝采纳并提示先创建该类或拒绝该结果；MUST NOT 用当前选中类别或其它默认类静默顶替。接受写入的每条几何 MUST 带 `origin=assist` 与当时模型快照。

#### Scenario: 自动标注类不在词表则拒绝采纳
- **WHEN** 某条自动标注的类名不在本数据集词表中（无匹配 `classId`），用户点击接受
- **THEN** 系统报错且不写入标注；不创建未定义类别，也不改派为其它已有类别

#### Scenario: 加类后可按类名重新绑定旧自动标注
- **WHEN** 自动标注生成时类名尚不在词表（`classId` 空、仅有 `labelHint`），用户随后创建并启用同名类别再接受该结果
- **THEN** 系统按当前词表将 `labelHint` 解析为 `classId` 并写入标注；不得要求用户必须重新跑一遍自动标注（若仍无法解析则仍报错）

#### Scenario: 采纳自动标注后保留或落到交出口
- **WHEN** 用户采纳一条或多条自动标注写入工作标注
- **THEN** 若该成员已有 `ready` / `in_review` / `rejected` 则保留原状态只更新 shapes；若尚无记录则按角色与 `review_mode` 写入交本张目标态（`ready` 或 `in_review`）；写入条目标为自动标注并更新标注时间

### Requirement: 工作区几何须带来源
每条工作区 `shapes.items[]` SHALL 有稳定 `id`，并记录来源 `origin`：`manual`（人工）、`assist`（自动标注）、`import`（导入或服务器加载标签）。`assist` MUST 同时写入当时模型 id 与显示名快照；其它来源 MUST NOT 填写模型字段。整张图来源 MUST 只由当前几何 `origin` 集合派生：无工作标注记录为未标注；无几何为无目标；仅一种来源则显示人工标注 / 自动标注 / 导入标注；多种来源显示混合标注，自动项列出模型显示名。MUST NOT 用「曾接受 AI」或成员级模型字段推断来源。人手改几何或改类 MUST 保留该条原来源。保存时服务端裁定：已有 `id` 保留库内来源；无 `id` 或未知 `id` 的新条目标为 `manual`。客户端 MUST NOT 把新条目标成 `assist`。缺 `origin` 的旧条目标示「来源未记录」，MUST NOT 回填或猜测。

#### Scenario: 手动画框记为人工
- **WHEN** 用户在标注台新画一条检测框并提交
- **THEN** GET 该条 `origin` 为 `manual`，整张图显示「人工标注」

#### Scenario: 接受自动标注记模型
- **WHEN** 用户接受某检测模型给出的一条建议
- **THEN** 该条 `origin` 为 `assist`，并带该模型 id 与显示名快照；详情显示「自动标注」及模型名

#### Scenario: 人工补画后为混合
- **GIVEN** 某图已有一条 `assist` 几何
- **WHEN** 用户再手动画一条框并提交
- **THEN** 整张图显示「混合标注」，并仍能看到自动标注所用模型名

#### Scenario: 客户端不得伪造自动来源
- **WHEN** 客户端 PUT 一条无已有 `id` 的几何且自称 `origin=assist`
- **THEN** 系统将该条写成 `manual`（或拒绝该伪造字段），不得记为自动标注

### Requirement: 记录标注、通过与打回时间
工作标注 SHALL 持久化最近一次：`annotated_at` / `annotated_by`（交审或提交）、`approved_at` / `approved_by`（变为 `ready`）、`rejected_at` / `rejected_by`（及可选原因）。交审或提交 MUST 更新标注时间。审核关闭下的提交，以及审核开启时负责人免自审提交，MUST 同时写入通过时间。负责人通过待审 MUST 写入通过时间。驳回 MUST 写入打回时间。打回后再交审 MUST 保留最近一次打回字段；当前是否待改只看 `status`。缺字段时 MUST NOT 用 `updated_at` 冒充上述时间。产品 UI（标注台、数据集图片详情）MUST 展示已有的来源与三个时间。

#### Scenario: 提交写下标注时间
- **GIVEN** 数据集 `review_mode=off`
- **WHEN** 用户提交本张
- **THEN** `annotated_at` 非空，且 `approved_at` 与此次提交同一时刻

#### Scenario: 交审只写标注时间
- **GIVEN** 数据集 `review_mode=on`，标注员交本张
- **WHEN** 状态变为 `in_review`
- **THEN** `annotated_at` 非空，`approved_at` 仍为空

#### Scenario: 通过写下通过时间
- **GIVEN** 成员标注为 `in_review`
- **WHEN** owner 通过
- **THEN** 状态为 `ready` 且 `approved_at` / `approved_by` 非空

#### Scenario: 再交审仍保留打回时间
- **GIVEN** 成员曾被驳回，`rejected_at` 非空
- **WHEN** 标注员改完后再次交审，状态变为 `in_review`
- **THEN** 最近一次 `rejected_at` / `rejected_by` 仍可读；界面不以打回时间把该张显示为驳回待改

### Requirement: 标注状态（单一发版就绪态）
工作标注 `status` SHALL 为以下之一：
- **`in_review`（待审）**：已交审，等待负责人审核（仅 `review_mode=on` 路径出现）
- **`rejected`（驳回待改）**：负责人驳回，须修改后再交审
- **`ready`（已就绪）**：**唯一**可发版态

无工作标注记录视为**未处理**（不是库内 status）。**不得**再使用用户可见的 `draft` 状态；历史 `draft` 迁移：有驳回元数据 → `rejected`，否则 → `ready`。历史 `submitted` MUST 视为 `ready`。

发版就绪 **只认** `ready`。当前是否驳回待改 MUST 只看 `status=rejected`，MUST NOT 仅因 `rejected_at` 非空而视为仍待改。每条几何 MUST 有稳定 `id` 与 `origin`（`manual` / `assist` / `import`）；`assist` MUST 带模型快照。工作标注 MUST 记录最近一次 `annotated_at`、`approved_at`、`rejected_at`；交审后再交审 MUST 保留最近一次打回字段。

#### 状态转换（总表）

**审核关（`review_mode=off`）**
- 未处理 →（提交 / 切图收口）→ `ready`
- （无 `in_review` / `rejected` 主路径）

**审核开（`review_mode=on`）**
- 未处理 →（标注员交审 / 切图收口）→ `in_review`
- 未处理 →（负责人本人提交 / 切图）→ `ready`（免自审）
- `in_review` →（负责人通过）→ `ready`
- `in_review` →（负责人驳回，可选 `reject_reason`）→ `rejected`
- `rejected` →（标注员交审 / 切图收口）→ `in_review`
- 负责人可将范围内全部 `in_review` 批量通过或批量驳回（服务端范围接口，禁止前端拼 id）

产品主路径：切换成员或离开标注台时，有未保存改动 SHALL 按上表自动写入目标态。标注台顶栏只保留单张「提交」/「交审」（停在本张时用）；MUST NOT 再提供「提交全部 / 全部交审」入口（驳回待改改完后切图即可再交）。MUST NOT 提供「仅存草稿」入口。

自动标注与人工标注共用本状态机。每次状态推进 MUST 按「记录标注、通过与打回时间」更新对应时间字段。

#### Scenario: 无审核时提交即就绪
- **GIVEN** 数据集 `review_mode=off`
- **WHEN** 用户将本张标记为完成（或切图触发自动保存）
- **THEN** 状态为 `ready`

#### Scenario: 需审核时交审进待审
- **GIVEN** 数据集 `review_mode=on`
- **WHEN** 标注员交本张或切图自动保存
- **THEN** 状态为 `in_review`（不是 `ready`）

#### Scenario: 审核开启时负责人自己标注免审
- **GIVEN** 数据集 `review_mode=on` 且当前用户为项目 `owner`
- **WHEN** 其交本张或切图自动保存
- **THEN** 状态为 `ready`（不是 `in_review`）；标注台主按钮文案为「提交」，不得对本人标注展示「交审」

#### Scenario: owner 通过待审
- **GIVEN** 成员标注为 `in_review`
- **WHEN** owner 通过
- **THEN** 状态变为 `ready`，shapes 不变；产品 SHOULD 自动跳到下一张待审

#### Scenario: owner 驳回待审
- **GIVEN** 成员标注为 `in_review`
- **WHEN** owner 驳回（可填原因）
- **THEN** 状态变为 `rejected`，`rejected_at` / `rejected_by` 非空，可选 `reject_reason`；shapes 保留；待办计入「驳回待改」；标注台展示驳回原因；SHOULD 跳到下一张待审

#### Scenario: 非 owner 不得直接就绪（审核开启时）
- **GIVEN** `review_mode=on` 且用户仅有 annotator
- **WHEN** 其尝试将标注写为 `ready`
- **THEN** 系统拒绝

#### Scenario: 不得再写入 draft
- **WHEN** 客户端请求将标注 status 写为 `draft`
- **THEN** 系统拒绝

### Requirement: 未标注与无目标（负样本）区分
系统 MUST 区分「尚未处理」与「已确认无检测目标」：
- **未标注**：该成员尚无工作标注记录；MUST NOT 视为训练用负样本。
- **无目标 / null**：存在工作标注且 `status = ready`，且 shapes 中无几何项；MAY 作为负样本进入发版与导出。
系统 SHALL 允许将空 shapes 写为 `ready`（显式无目标）。产品 UI SHOULD 将「就绪且无框」展示为无目标，且 MUST NOT 与未标注混淆。

#### Scenario: 空就绪表示无目标
- **WHEN** 用户使某成员变为 `ready` 且 shapes 不含几何项
- **THEN** 计数属于已就绪而非未标注

#### Scenario: 未标注不得当作负样本
- **WHEN** 某成员尚无工作标注记录
- **THEN** 发版条件仍视为未完成；MUST NOT 等同于已确认无目标

#### Scenario: 有框则不是未标注
- **WHEN** 某成员工作标注中已有几何项（无论 in_review / rejected / ready）
- **THEN** 进度与筛选不得将其列为未标注

### Requirement: 标注进度可见
工作区标注台 SHALL 展示进度：未处理、驳回待改（`rejected`）、待审（`in_review`；仅 `review_mode=on`）、已就绪（`ready`）与总成员数。胶片条 MUST 能区分上述状态并支持筛选与跳到下一未处理。`ready` 且无框 SHOULD 显示为无目标。主操作按角色只展示下一步（交审或提交 / 通过 / 驳回 / 批量）；不得提供「草稿」按钮。胶片右键覆盖标为无目标、提交/交审；开审核且负责人含通过/驳回。

#### Scenario: 胶片右键标为无目标
- **WHEN** 用户在可写标注台上对胶片某成员右键选择「标为无目标」（有框时须确认清空）
- **THEN** 该成员工作标注为 `ready` 且无几何项（审核开启且非负责人时可为先交审空框，通过后同效）

#### Scenario: 看到阶段进度
- **WHEN** 用户打开含若干成员的数据集工作区标注台
- **THEN** 界面显示未处理 /（若有）驳回待改 /（若开启审核）待审 / 已就绪数量

#### Scenario: 审核关闭时不展示待审筛选项
- **GIVEN** `review_mode=off`
- **WHEN** 用户查看标注台筛选
- **THEN** 无「待审」筛选项；进度不强调待审桶

#### Scenario: 只看未标注
- **WHEN** 用户将胶片条筛选为「未标注」
- **THEN** 列表仅显示尚无工作标注记录的成员

#### Scenario: 打开图片时状态与库一致
- **WHEN** 用户打开某成员且库中已有工作标注
- **THEN** 前端成员状态与该标注一致（至少不再显示为未标注）；若列表滞后导致状态桶变化，进度计数一并纠正

#### Scenario: 状态变更后进度与筛选总数一致
- **GIVEN** 胶片条按某状态筛选（如未处理 / 待审 / 驳回待改）
- **WHEN** 用户交审、通过、驳回或采纳自动标注使当前成员离开该状态桶
- **THEN** 进度各桶计数更新，且该筛选下的成员总数（分页分母）同步减少

#### Scenario: 跳到下一张未标注
- **WHEN** 用户触发「下一张未标注」且后方仍有未处理成员
- **THEN** 标注台打开该成员，并将筛选切到「未处理」且按该筛选重拉成员页

#### Scenario: 上一张下一张遵循当前筛选
- **WHEN** 用户按某状态筛选并点击上一张/下一张
- **THEN** 导航仅在该筛选结果内移动

### Requirement: 批量审核（负责人）
系统 SHALL 提供服务端范围接口（禁止前端拼 id）：
- **批量通过**：owner 将数据集内全部 `in_review` → `ready`。
- **批量驳回**：owner 将数据集内全部 `in_review` → `rejected`（可选统一 `reject_reason`）。

产品标注台可为上述动作提供「全部通过 / 全部驳回」。标注员侧批量交审不作为产品入口；改完后切图或点单张「交审」即可。服务端 MAY 保留 `submit-rejected` 供兼容调用。

#### Scenario: 批量通过待审
- **WHEN** owner 触发全部通过且存在若干 `in_review`
- **THEN** 这些记录变为 `ready`

### Requirement: 工作区与版本浏览分离
默认标注台绑定**数据集工作区**（实时可编辑）。按版本打开时 MUST 进入只读快照模式，展示该版本冻结的 shapes，不得写入工作区标注接口或改写版本快照。

#### Scenario: 工作区可编辑
- **WHEN** 用户从数据集进入标注台（未指定版本）
- **THEN** 可保存/提交工作标注，顶栏或等价位置标明工作区

#### Scenario: 版本模式只读
- **WHEN** 用户从版本列表打开某版本浏览
- **THEN** 画布与列表展示该版本快照标注，保存/提交入口不可用（或不可写）

### Requirement: 标注台切换数据集
工作区标注台 SHALL 提供本项目数据集切换入口：用户点击后打开确认式弹层再选择目标集（避免顶栏下拉误触）。切换 MUST 更新客户端持久化 `labeltrace.project.dataset`（写入新 `id`/`name`；换 id 时 MUST 清空其 `assetId`/`versionId` 子树，与归属嵌套一致）。版本只读模式下 MUST NOT 用该入口改写版本上下文。尚无数据集上下文时，用户 SHALL 能在标注台本页从弹层列表中选择进入，不必先经数据集页。

#### Scenario: 弹层切换数据集并持久化
- **WHEN** 用户在工作区标注台打开切换弹层并选择另一数据集
- **THEN** 标注台绑定到新数据集；`labeltrace.project.dataset` 更新为该集的 id/name，且原子树已清空

#### Scenario: 无选中时在标注台选择数据集
- **WHEN** 用户打开标注台且尚无 dataset 上下文，项目内已有数据集
- **THEN** 可在本页打开弹层选择数据集进入工作区标注

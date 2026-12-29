# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: 标注状态（单一发版就绪态）
工作标注 `status` SHALL 为以下之一：
- **`in_review`（待审）**：已交审，等待负责人审核（仅 `review_mode=on` 路径出现）
- **`rejected`（驳回待改）**：负责人驳回，须修改后再交审
- **`ready`（已就绪）**：**唯一**可发版态

无工作标注记录视为**未处理**（不是库内 status）。**不得**再使用用户可见的 `draft` 状态；历史 `draft` 迁移：有驳回元数据 → `rejected`，否则 → `ready`。历史 `submitted` MUST 视为 `ready`。

发版就绪 **只认** `ready`。当前是否驳回待改 MUST 只看 `status=rejected`，MUST NOT 仅因 `rejected_at` 非空而视为仍待改。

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

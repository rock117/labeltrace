# Spec Delta

## Purpose

为素材提供项目级扁平标签，用于跨目录筛选与组数据集；P0 不要求标签分组。

## ADDED Requirements

### Requirement: 管理扁平标签
系统 SHALL 允许在项目内创建、列出、改名与删除标签，且同一项目内标签名称唯一。列表响应 MUST 含：名称、创建时间、创建人（可空历史行）、库可见素材挂载数 `asset_count`。产品 UI（标签页）SHALL 以与 YOLO类别页一致的**表格**展示：名称、素材数、创建人、创建时间；有写权限时提供改名/删除。标签页 MUST NOT 再嵌套「选中标签后的素材详情」面板（打标签走素材库；跨库按标签找素材走「素材搜索」）。

#### Scenario: 创建标签
- **WHEN** 用户在项目中创建标签 `夜班`
- **THEN** 该标签可用于挂到本项目素材上，且记录创建人

#### Scenario: 标签重名
- **WHEN** 用户创建与项目中已有名称相同的标签
- **THEN** 系统拒绝该请求

#### Scenario: 标签页表格展示
- **WHEN** 项目已有若干标签，用户打开标签页
- **THEN** 以表格列出名称、素材数、创建人、创建时间（及写权限下的操作）；页面不展示选中行下方的素材网格

#### Scenario: 改名标签
- **WHEN** 有写权限的用户将标签 `夜班` 改名为 `夜班巡检`
- **THEN** 列表与素材关联均使用新名称

#### Scenario: 删除标签
- **WHEN** 有写权限的用户删除标签 `夜班`
- **THEN** 标签从项目中移除，素材上该标签关联一并清除；素材二进制保留

### Requirement: 素材挂载与摘除标签
系统 SHALL 允许给素材挂多个标签、摘除标签，且不得影响素材二进制或所在目录。

#### Scenario: 挂多个标签
- **WHEN** 用户给素材挂上 `夜班` 与 `产线A`
- **THEN** 两个标签均与该素材关联

#### Scenario: 摘除标签
- **WHEN** 用户从素材上移除标签 `夜班`
- **THEN** 该素材不再匹配要求该标签的筛选

### Requirement: 按标签筛选素材
系统 SHALL 支持按标签筛选列出素材（所选标签取并集，命中任一即可；API 分页 `limit`/`offset`/`total`）。产品 UI SHALL 在侧栏提供「标签」入口（表格管理标签，见上）；素材库 SHALL 允许对素材挂载/摘除标签，并可按标签筛选当前库内库可见视频/图片。跨库检索见「项目级素材搜索」。标签名列表本身通常较短，可不分页。

#### Scenario: 多标签并集筛选
- **WHEN** 用户用标签 `夜班` 与 `产线A` 筛选
- **THEN** 系统返回具备其中任一标签的素材

#### Scenario: 素材库按标签浏览
- **WHEN** 用户在素材库按标签 `夜班` 筛选
- **THEN** 界面按页列出挂有 `夜班` 的库可见素材；无素材时给出空态说明

### Requirement: 项目级素材搜索
系统 SHALL 提供项目级库可见素材检索：范围限定 `library_visible` 且 `media_kind ∈ {image, video}`（不含 frame）。`GET /projects/{projectId}/assets` MUST 支持可选筛选：`q`（`filename` 子串、大小写不敏感）、`media_kind`（`image`/`video`，可多值）、`tag_ids`（多选并集，命中任一即可）、`library_id`（按主归属 `Asset.library_id`，非挂载表）、`created_by`（上传/创建者）、`created_from` / `created_to`（入库时间，`YYYY-MM-DD` 或 ISO）。新建素材 MUST 写入 `assets.created_by`（历史行可空）。响应 MUST 分页（`items`/`total`/`limit`/`offset`）；每项至少含 `id`、`filename`、`media_kind`、`library_id`、`library_name`（可空）、`tags`（`id`+`name`）、`created_by`、`created_by_username`、`created_at`。产品 UI SHALL 以侧栏「素材」分组下的「素材搜索」页提供表格与上述筛选（标签可多选点选；名称输入防抖）；表格 MUST 含缩略图、截断文件名、上传人、创建时间；支持预览与「打开所在素材库」。有写权限时 MUST 支持多选**图片**并批量加入数据集（跨页勾选可保留；视频不可直接加入数据集，勾选禁用并提示抽帧）：点「加入数据集」后 MUST 弹框选择目标数据集，MUST NOT 把数据集下拉放在筛选栏旁以免误认为搜索条件；加入进行中状态仅作用在弹框确认按钮。筛选条件宜反映在 URL；改筛选 MUST 重置到第 0 页。

#### Scenario: 组合筛选
- **WHEN** 用户在素材搜索页指定名称含 `夜`、类型视频、标签 `夜班` 或 `产线A`（并集）、上传人、时间范围、主归属素材库 `产线A`
- **THEN** 仅返回同时满足名称/类型/上传人/时间/库条件，且至少挂有所选标签之一的库可见视频；结果分页展示缩略图、名称、类型、标签、所属素材库、上传人、创建时间

#### Scenario: 仅标签并集（API）
- **WHEN** 客户端请求 `GET /projects/{id}/assets?tag_ids=…&tag_ids=…`（多 UUID）
- **THEN** 返回挂有其中任一标签的库可见 image/video

#### Scenario: 按上传人与时间
- **WHEN** 客户端请求 `created_by` 与 `created_from`/`created_to`
- **THEN** 仅返回该创建者且入库时间落在闭区间内的库可见素材（无 `created_by` 的历史行不匹配该上传人筛选）

#### Scenario: 筛空与无素材空态可区分
- **WHEN** 项目有素材但当前筛选无匹配
- **THEN** 界面给出「无匹配」类空态（而非「还没有任何素材」）

#### Scenario: 多选图片加入数据集
- **WHEN** 有写权限的用户在素材搜索勾选若干图片并点「加入数据集」，在弹框中选择目标数据集并确认
- **THEN** 这些图片以引用方式加入该数据集；筛选栏旁不出现数据集下拉；视频行不可勾选加入

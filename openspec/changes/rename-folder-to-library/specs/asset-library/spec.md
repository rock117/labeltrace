# Spec Delta

## RENAMED Requirements

### Requirement: 可嵌套目录树
**FROM**: `### Requirement: 可嵌套目录树`
**TO**: `### Requirement: 可嵌套素材库树`

### Requirement: 重命名目录
**FROM**: `### Requirement: 重命名目录`
**TO**: `### Requirement: 重命名素材库`

### Requirement: 上传素材到目录
**FROM**: `### Requirement: 上传素材到目录`
**TO**: `### Requirement: 上传素材到素材库`

### Requirement: 库可见素材的目录归属
**FROM**: `### Requirement: 库可见素材的目录归属`
**TO**: `### Requirement: 库可见素材的素材库归属`

### Requirement: 按目录列出库可见素材
**FROM**: `### Requirement: 按目录列出库可见素材`
**TO**: `### Requirement: 按素材库列出库可见素材`

### Requirement: 删除目录（含子树）
**FROM**: `### Requirement: 删除目录（含子树）`
**TO**: `### Requirement: 删除素材库（含子树）`

## ADDED Requirements

### Requirement: 无根目录产品概念
系统 SHALL 将项目内每个归档节点称为素材库（可嵌套）；MUST NOT 向用户呈现「根目录」实体或文案。项目级未选中任一素材库时，SHALL 仅展示该项目的顶层素材库列表（空态引导创建），MUST NOT 在该状态接受上传。

#### Scenario: 落地为素材库列表
- **WHEN** 用户打开项目素材库页且尚未选中任一素材库
- **THEN** 系统以表格展示顶层素材库列表（名称、图片数量/子素材库数量、创建时间、创建人；有写权限时含重命名/删除），表头提供创建素材库入口；或为空态创建引导；界面不含「根目录」字样，且上传不可用直至选中或创建并进入某个素材库

#### Scenario: 进入素材库浏览
- **WHEN** 用户在顶层列表中点选某个素材库
- **THEN** 系统进入该素材库，展示其直接子素材库与库内素材（视频/上传图片）

#### Scenario: 顶层素材库即归档节点
- **WHEN** 用户创建名称唯一的顶层素材库 `缺陷样本`（无父素材库）
- **THEN** 该素材库出现在项目顶层列表中，可进入并上传素材

## MODIFIED Requirements

### Requirement: 可嵌套素材库树
系统 SHALL 允许在项目内于父素材库下创建子素材库（可多层嵌套），且同级素材库名称唯一。一个项目 SHALL 拥有零个或多个顶层素材库（无父节点），而非单一隐含根目录。

#### Scenario: 创建嵌套素材库
- **WHEN** 用户在父素材库 `缺陷样本` 下创建素材库 `划痕`
- **THEN** 该素材库出现在父素材库下，并可通过路径访问

#### Scenario: 同级重名冲突
- **WHEN** 用户创建与已有同级素材库同名的素材库
- **THEN** 系统拒绝该请求

#### Scenario: 子素材库列表带直接素材数量
- **WHEN** 素材库 A 的子素材库 B 内直接有 2 个库可见视频和 1 张上传图片（不含 B 的子孙素材库，不含抽帧 frame）
- **THEN** 列出 A 的子素材库时，B 带视频数 2 与图片数 1

### Requirement: 重命名素材库
系统 SHALL 允许有写权限的成员重命名素材库；同级名称仍须唯一；重命名后 MUST 更新该素材库及其子孙素材库的展示用 `path`。

#### Scenario: 重命名素材库
- **WHEN** 用户将素材库 `划痕` 重命名为 `划痕-v2`，且同级无冲突
- **THEN** 素材库名称与路径更新，其子素材库路径前缀同步更新

#### Scenario: 重命名素材库同级冲突
- **WHEN** 用户将素材库重命名为同级已存在的名称
- **THEN** 系统拒绝该请求

### Requirement: 上传素材到素材库
系统 SHALL 接受将图片上传到目标素材库，将二进制存于关系库之外的存储后端，并创建关联到该素材库的素材记录；经由素材库上传的素材 SHALL 默认为素材库可见。

#### Scenario: 上传新图
- **WHEN** 用户将新图片上传到某素材库
- **THEN** 系统经当前配置的存储后端写入文件、在该素材库下创建库可见素材，并返回素材标识

### Requirement: 库可见素材的素材库归属
素材库可见（`library_visible = true`）的 image/video SHALL 至少挂在一个素材库；同一素材（同一 `content_hash` / `asset_id`）MAY 同时出现在多个素材库，Blob 只存一份（local 与 MinIO/S3 相同，按 `storage_key`）。向已存在内容的素材库再次「上传」SHALL 增加挂载而非复制对象。移动 SHALL 使素材仅保留目标素材库挂载，且 storage key 不变。非库可见素材 MAY 无素材库挂载。素材库名与原始文件名 SHALL 支持 Unicode（含中文）及空格；展示用路径 MUST NOT 用作二进制 storage key。

#### Scenario: 多素材库共享同一素材
- **WHEN** 用户将已在素材库 A 中的同一视频/图片再上传（或入库）到素材库 B
- **THEN** 系统复用同一 `asset_id` 与 Blob，A 与 B 均可列出该素材，且不新增对象存储副本

#### Scenario: 移动库可见素材
- **WHEN** 用户将库可见素材移动到同项目下另一素材库
- **THEN** 素材仅出现在目标素材库下，且其 storage key 不变

#### Scenario: 中文与空格不影响存储键
- **WHEN** 用户在名为 `产线 A` 的素材库下上传文件名为 `图 1.jpg` 的图片
- **THEN** 系统保存可读的素材库名与文件名供展示，且 storage key 仍基于内容哈希而不包含该中文路径

### Requirement: 按素材库列出库可见素材
系统 SHALL 支持列出某素材库下直接包含的、且为素材库可见的素材；默认列表 MUST NOT 包含 `library_visible = false` 的素材。列表主键展示范围 MUST 仅含 `media_kind` 为 `image` 或 `video` 的库可见素材（`frame` MUST NOT 作为主列表条目）。系统 SHALL 支持按 `media_kind` 筛选，并支持分页（limit/offset）及总数。

#### Scenario: 浏览素材库内容
- **WHEN** 用户打开某素材库
- **THEN** 系统返回该素材库下库可见的 image/video 素材（可分页），不含 frame

#### Scenario: 按类型分页浏览
- **WHEN** 用户请求某素材库下 `media_kind=video`（或 `image`）且带 limit/offset
- **THEN** 系统仅返回该类型的一页结果，并提供可用于翻页的总数

#### Scenario: 导入隐藏素材不出现在素材库浏览
- **WHEN** 某素材 `library_visible = false` 且未挂到用户素材库
- **THEN** 普通素材库浏览结果中不包含该素材

### Requirement: 删除素材库（含子树）
系统 SHALL 允许有写权限的成员删除一个素材库及其全部子孙素材库。对仅挂在本子树内的库可见素材（`image` / `video`）SHALL 硬删（若视频曾抽帧，MUST 一并删除其未单独加入数据集的 `frame`）；对同时挂在子树外其它素材库的素材，SHALL 仅移除对本子树的挂载并保留 Asset/Blob。删除 MUST 为事务性：若子树内任一**待硬删**素材仍被数据集成员或已发版本引用，MUST 拒绝整次删除，素材库与素材均保持原状。二进制删除 MUST 仅移除 BlobStore 侧对象（含视频旁路封面）；对硬链接入库的素材 MUST NOT 删除服务器源目录或源文件。产品 UI SHALL 提供素材库删除入口（含确认），删除当前所在素材库后 MUST 回到父素材库，若无父则回到项目顶层素材库列表（不得称为根目录）。

#### Scenario: 删除空素材库
- **WHEN** 用户删除不含子素材库与库可见素材的素材库
- **THEN** 该素材库从树中消失

#### Scenario: 删除含子树与未引用素材
- **WHEN** 用户删除素材库 A，A 下有子素材库与未加入数据集的图/视频
- **THEN** A 与子孙素材库、其中库可见素材及对应 Blob（硬链仅摘 Blob 名）均被移除；服务器源文件仍在

#### Scenario: 子树内有引用则整次拒绝
- **WHEN** 用户删除素材库 A，但 A 或其子孙中某素材仍属于某数据集或出现在已发版本
- **THEN** 系统拒绝删除，A 与全部内容保持不变

### Requirement: 通过素材标识读取内容
系统 SHALL 通过素材标识提供内容读取（而非通过用户素材库路径拼 URL）；需要下载原始文件名时，SHALL 在响应中以适当方式携带原始 `filename`（支持非 ASCII）。**P0 内网部署**：素材 `content` 与视频 `poster` 接口 MUST NOT 要求登录令牌，以便浏览器原生 `<video>` / `<img>` 播放，并 SHALL 支持 HTTP `Range`（本地存储时返回 206），便于大视频边下边播与拖拽进度；列表与写操作仍须鉴权。知道 `assetId` 即可读内容（内网信任模型）。

#### Scenario: 用 assetId 读图
- **WHEN** 客户端请求某素材的内容接口（路径含 assetId）
- **THEN** 系统返回对应二进制，且不依赖 URL 中的中文或空格路径段

#### Scenario: 无 Token 读内容（内网）
- **WHEN** 客户端不带 Authorization 请求已存在素材的 `/content`
- **THEN** 系统返回对应二进制（本地存储且带 Range 时可返回 206）

#### Scenario: 视频 Range 拖拽
- **WHEN** 客户端对视频 content 发起带 `Range` 的请求
- **THEN** 系统返回 206 与请求字节范围（本地 BlobStore）

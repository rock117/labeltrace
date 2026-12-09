# Spec Delta

## Purpose

提供项目级素材库：可嵌套目录、上传到指定目录、移动与列表、内容哈希去重；支持非库可见素材（如导入）；对被数据集或版本引用的素材禁止软删除；前台删除只标 `is_deleted=1`，不删对象文件。物理删除仅平台超管。二进制经可配置存储后端保存。侧栏将「素材库」与「素材搜索」归入「素材」分组（非页内 Tab）。

## ADDED Requirements

### Requirement: 侧栏素材分组导航
产品 UI 侧栏 SHALL 将「素材库」与「素材搜索」置于「素材」分组下（子菜单，非同一页 Tab）。「素材」为分组标题；「素材库」进入既有归档浏览；「素材搜索」进入项目级检索页（见 asset-tags「项目级素材搜索」）。「版本」分组同理（版本列表 / 发布版本，见 dataset-versioning）。「标签」仍为一级入口（词表管理）。

#### Scenario: 侧栏子菜单
- **WHEN** 用户打开已选项目的工作区
- **THEN** 侧栏可见「素材」分组及其子项「素材库」「素材搜索」；当前路由为二者之一时对应子项为选中态

### Requirement: 素材库深链可分享
产品 UI MUST 在进入某一素材库时将 `library` 写入可分享 URL（如 `/p/:projectId/library?library=<id>`）；浏览视频/图片 Tab 宜用 `kind=`；打开某视频抽帧工作区时 MUST 写入 `video=`（及当前抽帧任务 `job=`）。打开带上述 query 的地址 MUST 进入对应素材库（经 API 校验归属并还原面包屑）；无效 id 则清空对应 query。侧栏再次点「素材库」回到项目根时 MUST 去掉 `library`/`video`/`job`。localStorage 仅作辅助，不得压过 URL。

#### Scenario: 进入素材库写入 URL
- **WHEN** 用户在素材库点进目录 A
- **THEN** 地址栏含 `?library=` 为 A 的 id

#### Scenario: 拷贝 URL 复现同一素材库
- **WHEN** 已登录用户打开 `/p/:projectId/library?library=A`（A 属于该项目）
- **THEN** 进入素材库 A（非仅项目根目录列表）

#### Scenario: 打开视频抽帧写入 video/job
- **WHEN** 用户在素材库打开某视频的抽帧弹层并选中抽帧任务 J
- **THEN** URL 含该视频 `video=` 与任务 `job=`

### Requirement: 可嵌套目录树
系统 SHALL 允许在项目内于父目录下创建子目录（可多层嵌套），且同级目录名称唯一。

#### Scenario: 创建嵌套目录
- **WHEN** 用户在父目录 `缺陷样本` 下创建目录 `划痕`
- **THEN** 该目录出现在父目录下，并可通过路径访问

#### Scenario: 同级重名冲突
- **WHEN** 用户创建与已有同级目录同名的目录
- **THEN** 系统拒绝该请求

#### Scenario: 子目录列表带直接素材数量
- **WHEN** 目录 A 的子目录 B 内直接有 2 个库可见视频和 1 张上传图片（不含 B 的子孙目录，不含抽帧 frame）
- **THEN** 列出 A 的子目录时，B 带视频数 2 与图片数 1

### Requirement: 重命名目录
系统 SHALL 允许有写权限的成员重命名目录；同级名称仍须唯一；重命名后 MUST 更新该目录及其子孙目录的展示用 `path`。

#### Scenario: 重命名目录
- **WHEN** 用户将目录 `划痕` 重命名为 `划痕-v2`，且同级无冲突
- **THEN** 目录名称与路径更新，其子目录路径前缀同步更新

#### Scenario: 重命名目录同级冲突
- **WHEN** 用户将目录重命名为同级已存在的名称
- **THEN** 系统拒绝该请求

### Requirement: 重命名素材显示名
系统 SHALL 允许有写权限的成员更新库可见素材的显示用 `filename`；MUST NOT 因此改写 `storage_key` 或二进制内容。

#### Scenario: 重命名素材文件名
- **WHEN** 用户将某库可见素材的显示名改为新文件名
- **THEN** 列表与详情展示新名称，对象存储键与文件字节不变

### Requirement: 上传素材到目录
系统 SHALL 接受将图片上传到目标目录，将二进制存于关系库之外的存储后端，并创建关联到该目录的素材记录；经由目录上传的素材 SHALL 默认为素材库可见。

#### Scenario: 上传新图
- **WHEN** 用户将新图片上传到某目录
- **THEN** 系统经当前配置的存储后端写入文件、在该目录下创建库可见素材，并返回素材标识

### Requirement: 可配置的二进制存储后端
系统 SHALL 通过统一存储抽象读写素材（及同类）二进制，不得把本地路径或某一云厂商 API 写死在领域逻辑中。系统 MUST 支持至少两类后端：**本地文件系统**与 **S3 兼容对象存储**；具体启用哪一类（或哪一实例）由部署配置决定。

#### Scenario: 使用本地文件存储
- **WHEN** 部署配置将存储后端设为本地文件系统并上传一张新图
- **THEN** 后续可通过素材内容接口读回与上传一致的字节

#### Scenario: 使用 S3 兼容对象存储
- **WHEN** 部署配置将存储后端设为 S3 兼容服务并上传一张新图
- **THEN** 后续可通过素材内容接口读回与上传一致的字节

#### Scenario: 切换后端实现不影响元数据模型
- **WHEN** 在本地存储与对象存储两种配置下分别完成上传
- **THEN** 素材元数据均包含稳定的存储定位信息（如 backend 标识与 storage key），领域 API 行为一致

### Requirement: 内容哈希去重
系统 SHALL 对上传字节计算内容哈希；当项目内已存在相同哈希时，MUST 复用已有素材，不得再存一份重复二进制。

#### Scenario: 重复内容上传
- **WHEN** 用户上传的图片内容哈希在项目中已存在
- **THEN** 系统不创建第二份对象存储对象，并返回（或提示）已有素材标识

### Requirement: 库可见素材的目录归属
素材库可见（`library_visible = true`）的素材 SHALL 属于且仅属于一个目录；移动仅更新目录归属，不得拷贝二进制。非库可见素材 MAY 无目录归属。目录名与原始文件名 SHALL 支持 Unicode（含中文）及空格；展示用路径 MUST NOT 用作二进制 storage key。

#### Scenario: 移动库可见素材
- **WHEN** 用户将库可见素材移动到同项目下另一目录
- **THEN** 素材仅出现在目标目录下，且其 storage key 不变

#### Scenario: 中文与空格不影响存储键
- **WHEN** 用户在名为 `产线 A` 的目录下上传文件名为 `图 1.jpg` 的图片
- **THEN** 系统保存可读的目录名与文件名供展示，且 storage key 仍基于内容哈希而不包含该中文路径

### Requirement: 通过素材标识读取内容
系统 SHALL 通过素材标识提供内容读取（而非通过用户目录路径拼 URL）；需要下载原始文件名时，SHALL 在响应中以适当方式携带原始 `filename`（支持非 ASCII）。**P0 内网部署**：素材 `content` 与视频 `poster` 接口 MUST NOT 要求登录令牌，以便浏览器原生 `<video>` / `<img>` 播放，并 SHALL 支持 HTTP `Range`（本地存储时返回 206），便于大视频边下边播与拖拽进度；列表与写操作仍须鉴权。知道 `assetId` 即可读内容（内网信任模型）。

#### Scenario: 用 assetId 读图
- **WHEN** 客户端请求某素材的内容接口（路径含 assetId）
- **THEN** 系统返回对应二进制，且不依赖 URL 中的中文或空格路径段

#### Scenario: 无 Token 读内容（内网）
- **WHEN** 客户端不带 Authorization 请求已存在素材的 `/content`
- **THEN** 系统返回对应二进制（本地存储且带 Range 时可返回 206）

#### Scenario: 视频 Range 拖拽
- **WHEN** 客户端对视频 content 发起带 `Range` 的请求
- **THEN** 系统返回 206 与请求字节范围（本地 BlobStore）

### Requirement: 按目录列出库可见素材
系统 SHALL 支持列出某目录下直接包含的、且为素材库可见的素材；默认列表 MUST NOT 包含 `library_visible = false` 的素材。目录列表的主键展示范围 MUST 仅含 `media_kind` 为 `image` 或 `video` 的库可见素材（`frame` MUST NOT 作为目录主列表条目）。系统 SHALL 支持按 `media_kind` 筛选，并支持分页（limit/offset）及总数，以便目录内有成百上千条时按页浏览。

#### Scenario: 浏览目录内容
- **WHEN** 用户打开某目录
- **THEN** 系统返回该目录下库可见的 image/video 素材（可分页），不含 frame

#### Scenario: 按类型分页浏览
- **WHEN** 用户请求某目录下 `media_kind=video`（或 `image`）且带 limit/offset
- **THEN** 系统仅返回该类型的一页结果，并提供可用于翻页的总数

#### Scenario: 导入隐藏素材不出现在目录浏览
- **WHEN** 某素材 `library_visible = false` 且 `folder_id` 为空或未挂到用户目录
- **THEN** 普通目录浏览结果中不包含该素材

### Requirement: 引用中的素材禁止删除
若素材仍被任一未删除的数据集成员引用，或仍出现在任一未删除的已发布版本快照中，系统 MUST 拒绝软删除该素材。对象文件保持不动。物理删除仅平台超管在后台执行。

#### Scenario: 仍被数据集引用时删除失败
- **WHEN** 用户删除仍属于某数据集成员的素材
- **THEN** 系统拒绝删除并保持文件与元数据可用（`is_deleted` 仍为 0）

#### Scenario: 仅被历史版本引用时删除失败
- **WHEN** 素材已不在任何数据集工作区成员中，但仍存在于某已发布版本快照
- **THEN** 系统仍拒绝删除该素材

### Requirement: 删除目录（含子树）
系统 SHALL 允许有写权限的成员软删除一个目录及其全部子孙目录，并软删除其中挂在这些目录下的库可见素材（`image` / `video`）。若目录内视频曾抽帧，系统 MUST 一并软删除其未单独加入数据集的 `frame` 及抽帧任务记录。删除 MUST 为事务性：若子树内任一待删素材仍被数据集成员或已发版本引用，MUST 拒绝整次删除，目录与素材均保持原状。前台删除 MUST NOT 移除 BlobStore 对象，也 MUST NOT 删除服务器源目录或源文件。产品 UI SHALL 提供目录删除入口（含确认），删除当前所在目录后 MUST 回到父目录或根。

#### Scenario: 删除空目录
- **WHEN** 用户删除不含子目录与库可见素材的目录
- **THEN** 该目录从树中消失（`is_deleted = 1`）

#### Scenario: 删除含子树与未引用素材
- **WHEN** 用户删除目录 A，A 下有子目录与未加入数据集的图/视频
- **THEN** A 与子孙目录、其中库可见素材从前台消失；Blob 与服务器源文件仍在

#### Scenario: 子树内有引用则整次拒绝
- **WHEN** 用户删除目录 A，但 A 或其子孙中某素材仍属于某数据集或出现在已发版本
- **THEN** 系统拒绝删除，A 与全部内容保持不变

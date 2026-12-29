## ADDED Requirements

### Requirement: 服务端硬链接入库
系统 SHALL 允许项目负责人在产品 UI 填写服务器本地目录并启动加载任务：将目录内图片/视频以**硬链接**写入本地 BlobStore（`proj/{projectId}/assets/{hash}{ext}`），并按相对路径镜像生成素材库 Folder 树。MUST NOT 经浏览器上传文件。对源目录及其文件 MUST 只读：MUST NOT 创建、修改、移动、重命名或删除源路径。加载过程对源文件仅允许只读打开。硬链接 MUST 要求源路径与 `BLOB_LOCAL_ROOT` 位于同一文件系统；否则拒绝并返回可读错误。路径 MUST 落在生效白名单根之内：若 `system_settings.ingest_allow_roots` 非 NULL 则用数据库值，否则用环境变量 `INGEST_ALLOW_ROOTS`（多个根用 `;` 分隔，Linux/Windows 一致；也接受换行）；生效白名单为空时 MUST 拒绝加载。平台超管可在后台「配置管理 → 服务器入库」写入或删除库内白名单（删除后回退环境变量）。仅 `BLOB_BACKEND=local` 支持本能力。向 Blob 写入或删除时 MUST 先断开 Blob 侧目录项，MUST NOT 通过硬链接改写源 inode。产品内删除素材 MUST 只删除 Blob 侧硬链接（或仅逻辑删除），MUST NOT 删除源目录或源文件。

#### Scenario: 从服务器素材目录加载到素材库
- **WHEN** 负责人填写白名单内的素材根目录并开始加载，且该目录与 Blob 根同文件系统
- **THEN** 系统创建异步任务，将图/视频硬链接入库，素材库按相对路径出现对应目录与文件；源目录与源文件路径、内容均不变

#### Scenario: 素材记录保留源文件绝对路径
- **WHEN** 硬链接入库登记新 Asset，或复用尚无绝对路径的 Asset
- **THEN** `source_abspath` 为当时源文件的绝对路径，`source_path` 仍为相对入库根的路径。上传、抽帧、YOLO zip 导入不写 `source_abspath`

#### Scenario: 素材库/数据集页可查看服务器源目录
- **WHEN** 硬链接入库成功写入 Asset
- **THEN** MUST 同时写入显式 `source_root`（当次 `media_root` 或 `yolo_root`）；MUST NOT 依赖事后从绝对路径猜测根目录
- **WHEN** 用户打开素材库详情，且存在主归属为本库、`origin=ingest` 且 `source_root` 非空的素材
- **THEN** 页面展示这些 `source_root`（去重，可复制）
- **WHEN** 素材仅通过 `library_assets` 挂到本库、或历史行无 `source_root`
- **THEN** MUST NOT 因此展示服务器源目录（禁止路径剥皮 / dirname 兜底）
- **WHEN** 用户打开曾成功执行服务器加载且 `ingest_runs.dataset_id` 指向该集的数据集
- **THEN** 页面展示该任务的 `media_root` / `yolo_root`
- **WHEN** 数据集成员仅来自素材库勾选加入数据集（无绑定本集的 ingest 任务）
- **THEN** MUST NOT 因成员上的路径字段而展示服务器源目录

#### Scenario: 产品内删除不碰源文件
- **WHEN** 已硬链接入库的素材在产品中被删除，或 Blob 被覆盖写入
- **THEN** 源目录中的原文件仍存在且字节不变

#### Scenario: 路径不在白名单
- **WHEN** 负责人填写的路径不在 `INGEST_ALLOW_ROOTS` 下
- **THEN** 系统拒绝该请求

#### Scenario: 跨文件系统
- **WHEN** 源目录与 `BLOB_LOCAL_ROOT` 不在同一文件系统
- **THEN** 系统拒绝，不改为拷贝

### Requirement: 入库任务列表分页
系统 SHALL 以分页方式列出项目入库记录（`limit`/`offset`/`total`）。产品 UI MUST 按页浏览，不得一次拉满或仅用固定截断（如 50）冒充完成。

#### Scenario: 入库记录翻页
- **WHEN** 项目入库记录超过一页
- **THEN** UI 显示总数并提供上一页/下一页

### Requirement: 加载任务进度可恢复
系统 SHALL 将每次加载记为持久化记录（状态、进度统计、错误信息），经 JobBackend 执行。产品 UI SHALL 列出当前项目的历史与进行中任务。关闭浏览器后再次打开同一项目 MUST 仍能看到排队中 / 进行中 / 已完成 / 失败及失败原因。

#### Scenario: 关闭页面后再看进度
- **WHEN** 加载任务仍在进行中，用户关闭浏览器后重新打开该项目
- **THEN** 任务列表仍显示该次加载及其当前状态与进度

### Requirement: 可重复加载以更新
系统 SHALL 允许对同一素材根和/或 YOLO 根再次启动加载（同一项目同时仅一条进行中任务）。增量规则：
- 内容 hash 已存在：复用 Asset，不重复占盘
- 新文件：硬链接并登记
- 同一相对路径对应新 hash：登记新 Asset；若绑定数据集，用新成员替换该 `source_path` 的旧成员引用（旧成员行软删除，不删旧文件）
- YOLO 标签：写入或覆盖**工作区**标注；MUST NOT 改写已发布版本
- 源目录中消失的文件默认不从库或数据集移除

#### Scenario: 素材目录新增文件后再加载
- **WHEN** 负责人用同一素材根再次加载，且目录中出现新图片
- **THEN** 新图片进入素材库，已有未改动文件被复用

#### Scenario: YOLO 标签更新后再加载
- **WHEN** 负责人对已有数据集再次加载同一 YOLO 根，且某图的 label 已改变
- **THEN** 该数据集工作区标注更新为磁盘上的新标签；已发布版本保持不变

### Requirement: YOLO 目录加载到数据集
系统 SHALL 允许负责人指定含 `data.yaml` 的 YOLO 根目录，新建或更新数据集：按包内 split 加入数据集并写入标注。加载前产品 UI MUST **强制用户显式选择**任务类型之一：`detect` / `segment` / `obb` / `pose` / `classify`；未选不得提交。请求 MUST 携带所选 `profile`（缺省 MUST 拒绝；不得在 UI 层写死 `detect`）。任务类型决定 label 行如何解析；解析任一标签行失败时 MUST **立即失败**整次加载（status=failed），MUST NOT 跳过坏行继续成功。仅 owner 可启动。图像二进制仍走硬链接，默认不把 YOLO 包内图暴露为素材库目录条目（若同一 hash 已由素材根加载为库可见则保持库可见）。

#### Scenario: 加载前必须选择任务类型
- **WHEN** 负责人未选择任务类型
- **THEN** 「开始加载」不可用或提交被拒绝

#### Scenario: 标签解析失败则整次加载失败
- **WHEN** 负责人以与磁盘 label 格式不符的任务类型启动 YOLO 加载
- **THEN** 加载任务失败并给出可读错误，不得静默写入空/错标注后标为成功

#### Scenario: 加载已标注 YOLO 目录
- **WHEN** 负责人选择任务类型、填写 YOLO 根与新数据集名并开始加载
- **THEN** 系统创建数据集、成员与已提交工作区标注（按所选任务类型解析），素材以硬链接保存；写入的几何 `origin` 为 `import`，并有标注时间

# Spec Delta

## MODIFIED Requirements

### Requirement: 服务端硬链接入库
系统 SHALL 允许项目负责人在产品 UI 填写服务器本地目录并启动加载任务：将目录内图片/视频以**硬链接**写入本地 BlobStore（`proj/{projectId}/assets/{hash}{ext}`），并按相对路径镜像生成**素材库**树（可嵌套的 Library 节点，产品不称「根目录」）。MUST NOT 经浏览器上传文件。对源目录及其文件 MUST 只读：MUST NOT 创建、修改、移动、重命名或删除源路径。加载过程对源文件仅允许只读打开。硬链接 MUST 要求源路径与 `BLOB_LOCAL_ROOT` 位于同一文件系统；否则拒绝并返回可读错误。路径 MUST 落在部署配置 `INGEST_ALLOW_ROOTS` 白名单内；未配置白名单时 MUST 拒绝加载。仅 `BLOB_BACKEND=local` 支持本能力。向 Blob 写入或删除时 MUST 先断开 Blob 侧目录项，MUST NOT 通过硬链接改写源 inode。产品内删除素材 MUST 只删除 Blob 侧硬链接（或仅逻辑删除），MUST NOT 删除源目录或源文件。

#### Scenario: 从服务器素材目录加载到素材库
- **WHEN** 负责人填写白名单内的素材根目录并开始加载，且该目录与 Blob 根同文件系统
- **THEN** 系统创建异步任务，将图/视频硬链接入库，素材库按相对路径出现对应素材库节点与文件；源目录与源文件路径、内容均不变

#### Scenario: 素材记录保留源文件绝对路径
- **WHEN** 硬链接入库登记新 Asset，或复用尚无绝对路径的 Asset
- **THEN** `source_abspath` 为当时源文件的绝对路径，`source_path` 仍为相对入库根的路径。上传、抽帧、YOLO zip 导入不写 `source_abspath`

#### Scenario: 产品内删除不碰源文件
- **WHEN** 已硬链接入库的素材在产品中被删除，或 Blob 被覆盖写入
- **THEN** 源目录中的原文件仍存在且字节不变

#### Scenario: 路径不在白名单
- **WHEN** 负责人填写的路径不在 `INGEST_ALLOW_ROOTS` 下
- **THEN** 系统拒绝该请求

#### Scenario: 跨文件系统
- **WHEN** 源目录与 `BLOB_LOCAL_ROOT` 不在同一文件系统
- **THEN** 系统拒绝，不改为拷贝

### Requirement: YOLO 目录加载到数据集
系统 SHALL 允许负责人指定含 `data.yaml` 的 YOLO 根目录，新建或更新数据集：按包内 split 加入数据集并写入标注（剖面 detect/segment/obb/pose）。仅 owner 可启动。图像二进制仍走硬链接，默认不把 YOLO 包内图暴露为素材库浏览条目（若同一 hash 已由素材根加载为库可见则保持库可见）。

#### Scenario: 加载已标注 YOLO 目录
- **WHEN** 负责人填写 YOLO 根与新数据集名并开始加载
- **THEN** 系统创建数据集、成员与已提交工作区标注，素材以硬链接保存

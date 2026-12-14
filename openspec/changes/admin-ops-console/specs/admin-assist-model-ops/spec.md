# Spec Delta

## Purpose

扩展平台智能标注模型目录：支持描述、上传权重、从项目已生成模型引入，供标注台选型，与项目侧栏「模型库」用途分离但可引用其产物。

## ADDED Requirements

### Requirement: 模型描述
每条辅助模型目录项 MUST 可保存可选描述文本；超管创建/更新时可写入；标注台启用列表 MAY 展示描述摘要。

#### Scenario: 超管写入描述
- **WHEN** 超管创建或更新目录项并提交非空描述
- **THEN** 持久化成功；后续读取返回该描述

### Requirement: 上传权重登记
平台超管 MUST 能通过上传权重文件登记 detect 类目录项（至少支持 `.pt` / `.onnx`），以及 segment（智能点选）类目录项（须同时上传 encoder 与 decoder 两个 `.onnx`）。上传 MUST 经 BlobStore（或受控写入辅助权重存储），MUST NOT 要求运维手工把文件拷到任意盘符后再填绝对路径（路径填报方式仍可保留为另一来源）。

#### Scenario: 上传 pt 并启用
- **WHEN** 超管上传合法 `.pt` 文件并设为启用 detect 项
- **THEN** 目录项创建成功；标注台 detect 列表可见该项；本图建议选用该 id 时加载所传权重

#### Scenario: 上传 SAM 双文件并启用
- **WHEN** 超管同时上传合法 encoder/decoder `.onnx` 并设为启用 segment 项
- **THEN** 目录项创建成功；标注台 segment 列表可见该项；智能点选选用该 id 时可解析两套权重

#### Scenario: 非法后缀拒绝
- **WHEN** 超管上传非允许后缀的文件作为检测权重
- **THEN** 请求失败，不创建目录项

#### Scenario: 分割缺 decoder 拒绝
- **WHEN** 超管以 kind=segment 上传但未提供 decoder
- **THEN** 请求失败，不创建目录项

### Requirement: 从项目模型引入
平台超管 MUST 能从已有项目 `ml_models`（及可读权重文件）选择一项，登记为辅助检测目录项（可复制/引用存储定位并写描述）。引入 MUST 显式选择，禁止静默扫描全站自动建目录。

#### Scenario: 选用训练产物
- **WHEN** 超管选择某项目下 status=ready 且含可用权重文件的模型并确认为 detect 目录项
- **THEN** 目录持久化成功；权重定位可解析；标注台可选用

#### Scenario: 不可用模型拒绝
- **WHEN** 超管选择无权重文件或失败状态的项目模型
- **THEN** 请求失败，目录不变

### Requirement: 后台模型管理入口
独立后台 MUST 提供「模型管理」页（超管），含「模型列表」「添加模型」两页签：列表仅展示目录项（`source` 为 `upload` / `ml_model` / `preset` / `remote`；已废弃 `path`），含名称、类型、推理、路径、创建时间、描述、启用，并可编辑描述/启用/默认/Provider 与软删；MUST NOT 把 ENV 运维参数项铺进该列表。添加 MUST 支持官方预设一键安装、上传权重、从跨项目 ready 模型库勾选引入、或登记远程 HTTP（MUST NOT 以粘贴 UUID / 手工填服务器路径为主路径）。标注台智能标注可选模型 MUST 与本目录已启用项一致；目录为空时推理 MUST 明确报错。非超管 MUST 不可见写入口。

#### Scenario: 超管打开模型管理
- **WHEN** 平台超管进入后台模型管理
- **THEN** 可见列表页签与添加页签；列表仅含目录项与约定列；添加可选官方目录、上传、模型库勾选或远程 HTTP

#### Scenario: 登记远程 HTTP
- **WHEN** 超管在添加页签选择「远程 HTTP」，填写具名 Provider id 与 base_url 并提交
- **THEN** 系统登记 `source=remote` 且 `provider`≠`local` 的目录项；列表与标注台可见（远程标签）

#### Scenario: 从模型库勾选引入
- **WHEN** 超管打开「从模型库选择」并看到应用内 ready 且含权重的模型列表，勾选一项后提交
- **THEN** 系统登记 `source=ml_model` 的目录项且标注台可选（slug 可自动生成）；列表 MUST 来自项目 `ml_models`，MUST NOT 与运维 ENV 权重混列为同一来源

### Requirement: 官方预设一键安装
平台超管 MUST 能从服务端维护的官方预设列表浏览 X-AnyLabeling 同源模型动物园（固定有界 JSON，按 `provider` 分组；含 `runnable` 标记）。对 **runnable** 项 MUST 能入队后台任务（`job_type=assist_preset_install`，`mode=install`）下载权重并登记为启用的辅助模型目录项（`source=preset`）；任务成功后标注台 MUST 可选用（enabled=true）。对尚未接入推理的项 MUST 仍展示下载 URL，并 MUST 支持入队仅下载（`mode=download`）或复制地址；MUST NOT 将其登记为可跑目录项。重复安装同 slug MUST 在入队前拒绝。下载为长 IO，MUST 由 Job worker 执行且不跨长 IO 持有 HTTP Depends 会话；进度 MUST 可在后台「任务」查看，并可取消（文件间隙与下载分块协作取消）。下载进行中 job.result MUST 尽量提供可读字节进度（已下载 / 总大小若可知、当前文件名）；总大小未知时仍 MUST 上报已下载字节，MUST NOT 假装有精确总长。入队 payload 与进行中/完成 result MUST 带 `download_urls`（filename + url）；任务详情 UI MUST 单独展示「下载地址」列表（可点开外链），不得只埋在 JSON 原文里才看得见。

#### Scenario: 下载并启用后可选用
- **WHEN** 超管对未安装且 runnable 的官方预设点击安装（下载并启用）
- **THEN** API 立即返回 `job_id`（pending）；worker 完成后权重落入 ASSIST_WEIGHTS_DIR，创建 `source=preset` 且 enabled 的目录项；标注台对应 kind 列表可见该项

#### Scenario: 下载任务可见字节进度
- **WHEN** 官方预设下载任务正在拉取且服务端能获知 Content-Length
- **THEN** 任务进度含百分比，且结果摘要可见已下载与总大小（或等价可读文案）以及下载速度

#### Scenario: 任务详情可见下载地址
- **WHEN** 超管打开 `assist_preset_install` 任务详情（排队中、进行中或已完成）
- **THEN** 详情中单独列出各权重文件名与完整下载 URL（来自 payload / result 的 `download_urls`；若入队时未写入则按 slug 从官方预设补全）

#### Scenario: 重试后详情仍可见下载地址
- **WHEN** 超管对失败或已取消的官方模型下载任务点击重试
- **THEN** 新任务 payload 含 `download_urls`（可从原 payload/result 或预设 slug 补全）；打开新任务详情仍可见下载地址

#### Scenario: 未接入推理不可启用
- **WHEN** 超管对 runnable=false 的预设请求安装登记
- **THEN** 请求失败；仍可入队下载权重（有直链时）或复制 URL

#### Scenario: 已安装拒绝重复
- **WHEN** 超管对已安装的同 slug 预设再次请求安装
- **THEN** 请求失败（冲突），不入队，目录不变

#### Scenario: 可复制下载地址与分组浏览
- **WHEN** 超管打开官方预设列表
- **THEN** 列表按 provider 分组（可筛选/搜索）；每项展示权重下载 URL 并可复制（单文件或全部）

#### Scenario: 模型列表从本应用导出权重
- **WHEN** 超管在「模型列表」对已有 Blob/本地缓存的目录项点击「下载」
- **THEN** 浏览器从本应用拉取权重文件（单文件直接下；分割双文件为 zip）；MUST NOT 再走官方 Release URL（官方拉取仅在「添加模型 → 官方目录」）

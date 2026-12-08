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
独立后台 MUST 提供「模型管理」页（超管），含「模型列表」「添加模型」两页签：列表仅展示手动添加项（`source` 为 upload / ml_model），含名称、类型、路径、创建时间、描述、启用，并可编辑描述/启用/默认与软删；MUST NOT 把环境兜底权重或仅 path 登记项铺进该列表。添加 MUST 支持上传权重或从跨项目 ready 模型库勾选引入（MUST NOT 以粘贴 UUID / 手工填服务器路径为主路径）。标注台智能标注可选模型 MUST 与本目录已启用项一致。非超管 MUST 不可见写入口。

#### Scenario: 超管打开模型管理
- **WHEN** 平台超管进入后台模型管理
- **THEN** 可见列表页签与添加页签；列表仅含手动添加项与约定列；添加可选上传或模型库勾选

#### Scenario: 从模型库勾选引入
- **WHEN** 超管打开「从模型库选择」并看到应用内 ready 且含权重的模型列表，勾选一项后提交
- **THEN** 系统登记 `source=ml_model` 的目录项且标注台可选（slug 可自动生成）；列表 MUST 来自项目 `ml_models`，MUST NOT 与环境兜底权重混列为同一来源

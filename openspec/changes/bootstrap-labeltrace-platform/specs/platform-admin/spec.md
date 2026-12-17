## ADDED Requirements

### Requirement: 平台后台配置视图
平台超管后台 SHALL 提供「配置管理」导航分组及子页，展示当前生效配置（账号策略、服务器入库、AI 辅助、任务与日志、存储）。配置值 MUST 来自环境变量与/或数据库的真实生效来源；密钥类字段 MUST 脱敏。已有可写配置（如注册需审核）MUST 保持原有修改入口与行为不变，除非本 spec 明确改到配置页。

#### Scenario: 超管查看配置分组
- **WHEN** 平台超管打开后台「配置管理」下任一子页（如账号策略）
- **THEN** 页面列出该组配置项、当前值与来源（环境变量 / 数据库）；非超管 MUST 无法访问

#### Scenario: 注册审核仍走用户管理
- **WHEN** 超管需要修改「新注册需审核」
- **THEN** 仍通过用户管理既有开关（既有 `PUT /v1/admin/settings`）生效；配置管理账号策略页仅展示当前值，不改变该写入路径

#### Scenario: 密钥脱敏
- **WHEN** 配置视图包含 JWT 密钥或 S3 Secret 等敏感项
- **THEN** 响应与 UI 仅展示脱敏文本，不返回明文

### Requirement: 服务器入库白名单可入库配置
平台超管 SHALL 能在「配置管理 → 服务器入库」查看并修改生效白名单根目录。写入 MUST 存入 `system_settings.ingest_allow_roots`；删除库内配置 MUST 将字段置为 NULL 并回退环境变量 `INGEST_ALLOW_ROOTS`。生效解析 MUST 库优先于环境变量。

#### Scenario: 按条编辑白名单
- **WHEN** 超管在服务器入库页以表格查看根目录（`;` 分隔的原文拆成多行），并添加 / 编辑 / 删除其中一条
- **THEN** 系统将更新后的完整列表写入数据库；之后「从服务器目录加载」按库内白名单校验

#### Scenario: 添加不存在的目录被拒绝
- **WHEN** 超管添加一条服务器上不存在或不可读/不可进入的路径
- **THEN** 系统拒绝写入并返回可读错误；列表不变

#### Scenario: 展示目录可用性
- **WHEN** 超管打开服务器入库配置页
- **THEN** 每条根目录显示是否可用（存在、为目录、可读可进入）；重启后失效的路径仍可保留在列表中并标为不可用

### Requirement: AI 辅助运维配置可入库
平台超管 SHALL 能在「配置管理 → AI 辅助」查看并修改运维参数（权重目录、推理设备、下载 URL，以及仅供运维/导入脚本的默认 model id 与路径覆盖等）。写入 MUST 存入 `system_settings.assist_config`（JSON）；清除库配置 MUST 置为 NULL 并回退环境变量。生效解析 MUST：库内有覆盖键则用库值，否则用环境变量。保存后 MUST 使检测/分割模型缓存失效以便下次按新配置加载。这些配置 MUST NOT 作为标注台推理的第二条加载路径：推理选型与权重解析 MUST 仅来自后台「模型管理」已启用目录项；目录为空时 MUST 明确报错。

#### Scenario: 按条编辑 AI 辅助配置
- **WHEN** 超管在 AI 辅助页对某一配置项点编辑并确认
- **THEN** 系统仅将该键写入数据库覆盖；其它键不变；之后该键生效值来自数据库

#### Scenario: 删除单键库内覆盖
- **WHEN** 超管删除某一已入库覆盖的配置项
- **THEN** 该键从库内 JSON 移除并回退环境变量；其它键不变

#### Scenario: 运维配置不是推理冷启动兜底
- **WHEN** 后台模型目录某 kind 无任何启用项（或无默认项且请求未带 modelId），即使 ASSIST_* / assist_config 已配置默认权重
- **THEN** 自动标注/点选/批量自动标注 MUST 返回可读错误，要求先在「模型管理」添加并启用模型；MUST NOT 静默用 ENV/库内默认 id 加载

### Requirement: 远程 HTTP 与外部 Runner 分列
平台超管在「模型管理」添加/编辑时 MUST 将 **远程 HTTP** 与 **外部 Runner** 作为不同入口（分段控件可见），不得把 Runner 路径字段塞进「仅远程 HTTP」表单。

- **远程 HTTP**（`source=remote`）：登记任意可达的 HTTP 推理服务；`provider_options` 以用户填写的 `base_url` 等为主，MUST NOT 要求 `python_bin`。
- **外部 Runner**（`source=external_runner`）：配置本机独立 venv 的 `python_bin`、`model_path`、`adapter`（及可选 `device`/`dtype`）以启动 `tools/assist_ext`；路径 MUST NOT 写死在应用代码。表单 MUST NOT 要求用户填写 `base_url` 或端口；保存时系统 MUST 将调用地址规范为 `http://127.0.0.1:9101`（固定默认端口）。新增引擎以 adapter 注册扩展；界面用「推理引擎」展示，勿暴露 adapter 术语。

#### Scenario: 添加远程 HTTP 不含 Runner 字段
- **WHEN** 超管走「添加模型 → 远程 HTTP」并只填 Provider id 与 `base_url`
- **THEN** 保存后 `source=remote`；`provider_options` 无 `python_bin`/`adapter`；`launch_command` 为 null

#### Scenario: 配置 WeVisOne 类外部 Runner 无需 base_url
- **WHEN** 超管走「添加模型 → 外部 Runner」，填写本机已存在的 `python_bin`（如 `/data/wevisone/venv/bin/python`）、已存在的 `model_path`、`adapter=wevisone_vl`，不填 `base_url`
- **THEN** 保存后 `source=external_runner`；`provider_options.base_url` 为 `http://127.0.0.1:9101`（或与 `listen_port` 一致）；返回可读 `launch_command`；标注推理走本机回环地址，不在 LabelTrace 主进程加载该库

#### Scenario: 外部 Runner 路径不存在则拒绝提交
- **WHEN** 超管提交外部 Runner，且 `python_bin` 不是本机已有文件，或 `model_path` 在本机不存在
- **THEN** API MUST 返回可读校验错误且 MUST NOT 写入/更新该目录项

#### Scenario: 缺 Runner 三件套不捏造启动命令
- **WHEN** 模型未同时配置 `python_bin`、`model_path`、`adapter`
- **THEN** API 的 `launch_command` MUST 为 null；若仅有用户填写的 `base_url` 则按远程 HTTP（`source=remote`）可用

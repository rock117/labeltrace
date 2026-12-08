# Tasks

## 1. 用户运维

- [x] 1.1 `users.is_disabled` 模型注释 + Alembic 迁移；登录/注册发会话拒绝 disabled 与软删；`alembic upgrade head` 通过
- [x] 1.2 Admin 用户 API：列表支持 `include_deleted` / `is_disabled` 筛选；软删、恢复、禁用、启用；禁止操作自身；pytest 覆盖登录拒绝与 403
- [x] 1.3 后台「用户管理」页：筛选、软删/恢复/禁用/启用；`useActionPending` 按操作键；验证超管 UI 可见动作

## 2. 素材运维

- [x] 2.1 `GET /v1/admin/assets` 分页检索（q、media_kind、is_deleted、library_id/project_id）+ soft/restore/hard-delete；非超管 403；pytest 覆盖检索与硬删引用拒绝
- [x] 2.2 后台「素材管理」页：条件表单 + 分页列表 + 软删/恢复/硬删确认；验证筛选与操作只作用本行按钮

## 3. 智能标注模型管理

- [x] 3.1 `assist_models` 扩展 description/source/storage_* /ml_model_id + 迁移与注释；解析 upload/ml_model 权重；pytest 覆盖描述读写与缺权重错误
- [x] 3.2 Admin：上传建项（detect 单文件 + segment 双 ONNX）、从 ml_model 引入、CRUD 含描述；标注台列表可带描述摘要；pytest 非法后缀与引入失败
- [x] 3.3 后台「模型管理」页：列表/添加双页签；添加=上传（检测/分割）或从模型库勾选；列表列名称/类型/路径/时间/描述/启用；导航用户/素材/模型；指南同步
- [x] 3.4 官方预设：`presets.json` + `GET/POST .../presets` 安装；`source=preset` 进 CATALOG_SOURCES；后台「官方目录」一键下载启用；pytest 覆盖安装与冲突；指南同步
- [x] 3.5 官方目录对齐 X-AnyLabeling 动物园：`sync_xal_presets.py`、provider 分组 UI、runnable/仅下载权重；未接入推理不可 install
- [x] 3.6 指南：`docs/guides/智能标注模型说明.md`（已实现 / 未实现类别与接入工作项）
- [x] 3.7 官方预设下载/安装改为 `assist_preset_install` 后台 Job；API 返回 job_id；任务列表文案；pytest

## 4. 集成验收

- [x] 4.1 手工或 API：禁用用户不可登 → 启用可登；软删素材前台消失可恢复；上传 detect 模型后标注台可选并用该 modelId 建议（日志含 model_id）

## Workflow follow-up

- 实现完成后按需 archive / sync。

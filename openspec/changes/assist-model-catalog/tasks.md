# Tasks

## 1. Schema与解析

- [x] 1.1 新增 `assist_models` 模型（一文件一表 + 注释）与 Alembic 迁移（含 COMMENT、同 kind 默认唯一约束或等价保证）；`alembic upgrade head` 通过
- [x] 1.2 实现目录解析：`modelId` → 启用项 → kind 默认；目录空明确 Validation 错误（不回退 `ASSIST_*`）；单测覆盖成功路径与空目录/无效 id

## 2. API

- [x] 2.1 超管 CRUD：`/v1/admin/assist-models`（列表分页、创建、更新启用/默认、软删）；非超管 403；pytest 覆盖
- [x] 2.2 `GET /v1/assist-models?kind=` 仅返回启用项（写辅助权限）；路径字段对标注端脱敏或省略绝对盘符细节
- [x] 2.3 `suggest-image` / `suggest-click` / `batch` 落实 `modelId` 并写入建议/job payload；pytest 或手工断言用错 id 失败

## 3. 推理缓存

- [x] 3.1 Detector/Segmentor 缓存 key 含 model id；换模型不串权重；缺文件日志 + 可读错误

## 4. 前端

- [x] 4.1 Admin「辅助模型」页：列表 + 新建/编辑（kind、展示名、路径、启用、默认）；仅超管可见
- [x] 4.2 标注台：检测下拉（本图建议/批量）、分割下拉（点选）；列表空时提示到后台「模型管理」配置；选型可写入 `labeltrace.project.assist`（换项目清空）
- [x] 4.3 指南补一段：超管如何登记权重路径、标注台如何选型

## 5. 验收

- [x] 5.1 超管加两条 detect、设默认 → 标注台可选 → 换模型本图建议结果/日志 model_id 不同；停用后列表消失且请求旧 id 失败（API/单测覆盖选型失败与停用后列表；真权重 E2E 依赖本机权重文件）

## Workflow follow-up

- 实现完成后按项目流程 archive / sync（若需要进主 specs）。

# Proposal

## Why

标注与发版已闭环，下一步要用**不可变版本**做训练、沉淀**模型**，并用模型对素材库/数据集做**推测**与结果展示。当前平台止于 YOLO 导出，缺少训练编排、模型注册与推理任务。

## What Changes

- 新增项目级 **模型注册表**：外部导入权重，或训练成功后自动登记；列表/详情/下载。
- 新增 **训练 Run**：绑定数据集版本；可插拔执行器（P0=`mock`，预留 `local` / `external`）；全局默认 + 创建时可覆盖（负责人）；成功后登记 Model。
- 新增 **推测 Run**：选模型 + 输入（`library` | `dataset` | `assets`）；可插拔 Infer 执行器（P0=`mock`）；结果按素材分页只读展示（不写工作区标注；采纳预标另阶段）。
- 侧栏增加「模型」「推测」入口；版本详情可发起训练。
- **不**做：真实 GPU 训练/推理、在线服务部署、自动写入 `ready`、模型版本 DAG。

## Capabilities

### New Capabilities

- `project-models`：项目模型注册、导入、列表、下载、与训练产物关联
- `model-training`：基于版本的训练 Run、执行器抽象、mock、产物与模型登记
- `model-inference`：基于模型的推测 Run、输入声明、mock、结果只读展示

### Modified Capabilities

- （无）P0 不改标注写入契约；预标采纳另 change

## Impact

- 后端：新表 + Alembic；`TrainExecutor` / `InferExecutor`；job 类型 `model_train` / `model_infer`；API 与 BlobStore 存权重/假产物
- 前端：模型页、训练入口、推测页与结果浏览；AppShell 导航
- 配置：`TRAIN_EXECUTOR` / `INFER_EXECUTOR`（默认 `mock`）

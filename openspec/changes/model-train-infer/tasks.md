## 1. Schema & config

- [x] 1.1 新增模型表：`ml_models`、`ml_model_files`（一文件一表 + 注释）
- [x] 1.2 新增 `training_runs`、`inference_runs`、`prediction_items`
- [x] 1.3 Alembic 迁移（含 COMMENT ON）
- [x] 1.4 配置项 `TRAIN_EXECUTOR` / `INFER_EXECUTOR` 默认 `mock`

## 2. Executors & jobs

- [x] 2.1 `TrainExecutor` 抽象 + `MockTrainExecutor`（假 metrics + 假权重 put BlobStore）
- [x] 2.2 `InferExecutor` 抽象 + `MockInferExecutor`（假 rect；扫 library/dataset/assets）
- [x] 2.3 注册 job handler `model_train` / `model_infer`；claim 后不长占 DB 连接
- [x] 2.4 训练成功自动创建 Model + ModelFile

## 3. API

- [x] 3.1 模型：列表分页、导入 multipart、详情、下载、删除（owner）
- [x] 3.2 训练：POST 版本下创建、项目列表、详情
- [x] 3.3 推测：创建、列表、详情、predictions 分页
- [x] 3.4 权限：训练/导入/删模型 = owner；推测创建 = owner|annotator；读 = 成员

## 4. UI

- [x] 4.1 侧栏「模型」「推测」；路由与类型
- [x] 4.2 模型页：列表、导入、详情/下载
- [x] 4.3 版本详情发起训练 + 训练状态展示（可嵌模型页或简易块）
- [x] 4.4 推测页：创建表单（模型 + 输入类型/目标）+ Run 列表 + 结果只读浏览
- [x] 4.5 简短指南段落（docs/guides）说明 mock 训练/推测

## 5. Verify

- [ ] 5.1 手工或 API：mock 训练 → 模型列表出现 → mock 推测 → 结果分页可见

# Tasks

## 1. Schema & config

- [x] 1.1 新增 `assist_suggestions` 表（一文件一表 + 注释）并加 Alembic 迁移（含 COMMENT）；用 `alembic upgrade head` 验证
- [x] 1.2 配置项：`ASSIST_WEIGHTS_DIR`、默认 detect/sam 模型 id、ORT device；缺权重时 API 返回明确错误（pytest 或手工打一次）

## 2. Real ONNX runtimes（参考 X-AnyLabeling）

- [x] 2.1 `AssistDetector` 抽象 + YOLO ONNX 实现（letterbox/NMS/xyxy）；用真实或最小 `.onnx` fixture 跑通单测 `predict → boxes`
- [x] 2.2 `AssistSegmentor` 抽象 + SAM2 ONNX（marks → mask → rect/polygon）；单测或脚本对样例图点选出框
- [x] 2.3 权重解析：本地路径优先，否则下载到缓存目录；失败打日志且不假装成功
- [x] 2.4 类别名 → 数据集 `classId` 映射工具；未匹配返回 `labelHint` 无 classId（单测覆盖）

## 3. API & jobs

- [x] 3.1 `suggest-image` / `suggest-click`：成员校验、版本只读拒绝、close Session 后再读 Blob+推理、写入 suggestions；API 测试（可用小权重或跳过无权重环境但断言错误形态）
- [x] 3.2 `accept` / `reject` suggestions：接受合并进工作区 annotation（校验 enabled types）；拒绝清除；pytest 验证 shapes 变化
- [x] 3.3 `assist_batch` job handler + 创建/查询 API；claim 后不长占连接；范围含 unlabeled / asset_ids 上限
- [x] 3.4 GET 成员 suggestions；胶片条所需「有建议」字段或轻量批量查询

## 4. Annotate UI

- [x] 4.1 工具栏：智能点选、本图建议、批量预标；只读版本隐藏/禁用
- [x] 4.2 画布建议层叠绘 + 侧栏建议列表（接受/拒绝/补选类别）；空格/Esc 点选快捷键
- [x] 4.3 批量预标 Modal（范围、conf/iou、最多张数）+ 任务状态提示；胶片条角标
- [x] 4.4 指南段落（docs/guides）说明权重目录与三入口用法；并改 bootstrap `design.md`「智能辅助不在范围」与 annotation spec 中「不做模型辅助」表述，避免与本 change 冲突

## 5. Verify

- [ ] 5.1 真实权重下：本图建议 → 接受进 shapes；点选 → 接受；批量 → 打开成员见建议（手工或脚本清单勾完）

## Workflow follow-up

- Archive `ai-assist-annotate` after review

# Tasks

## 1. 契约与后端引擎

- [x] 1.1 为 `AssistDetector.predict` / `AssistInferenceProvider.detect` / `SuggestImageIn` / `run_suggest_image` 增加可选 `prompt`；闭集路径忽略；用现有 YOLO 本图建议回归测确认无 prompt 仍通过
- [x] 1.2 实现 `assist/grounding_dino_onnx.py`（对齐 XAL `grounding_dino` I/O + tokenizer），在 `detector.py` 按 `xal_type=grounding_dino` 路由；缺权重/编码失败须可读错误；单测或脚本：固定小图+prompt 能出框或明确失败信息
- [x] 1.3 Facade：开放词汇且 prompt 空时用数据集启用类名按 `A . B` 拼接；仍空则 4xx；`class_map` 映射短语；测缺 prompt/无类名拒绝与带 prompt 写建议

## 2. 目录与前端

- [x] 2.1 将纯 `grounding_dino` 预设标 `runnable=true`（`grounding_sam2` 保持 false）；后台任务类型列表含 `grounding_dino`；验证可「下载并启用」且标注台检测下拉出现
- [x] 2.2 标注台本图建议：开放词汇模型时露出提示词输入（可预填类名、可改）；请求带上 `prompt`；切回闭集不强制；只读快照仍禁用；列表 API 如缺 `xalType` 则补上供前端判断
- [x] 2.3（可选）批量预标 payload 透传同一 `prompt`；无则 job 内默认拼接；验证 grounding 模型批量不全盘静默空成功

## 3. 文档与验收

- [x] 3.1 更新 `docs/guides/智能标注模型说明.md`：GroundingDINO 标为已可用、提示词用法与依赖说明
- [x] 3.2 手测：启用 Grounding 预设 → 填/默认 prompt → 本图建议 → 接受进工作区；闭集模型无回归；`grounding_sam2` 仍不可启用

## Workflow follow-up

- 实现完成后按项目流程归档本 change（需用户明确要求再 archive）。

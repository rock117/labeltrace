# Design: grounding-dino-assist

## Context

- 现栈：`assist_models` → `resolve_assist_weight` → `AssistInferenceProvider`（`local` / HTTP JSON）→ Facade 映射类名 → `assist_suggestions`。见 proposal Why。
- `AssistDetector.predict` / Provider `detect` 今日仅 `image + conf + iou`，无文本条件；`presets.json` 已有 `grounding_dino` 项且 `runnable=false`。
- 闭集路由在 `assist/detector.py` 按 `xal_type` 分支；建议契约已统一为 `AssistProposal`（rect + label_hint + score）。

## Goals / Non-Goals

**Goals:**

- 本图建议路径跑通 GroundingDINO 量化 ONNX（文本 → 框建议 → 显式采纳）。
- API/UI 增加可选 `prompt`；开放词汇模型可默认用数据集类别名拼接。
- 仅将已实现的 `grounding_dino` 预设标 runnable。

**Non-Goals:**

- `grounding_sam2`、远程 VL Grounding、视频多帧。
- 改工作区 shapes 主模型或绕过建议层。
- 强制批量预标必须用 Grounding（批量透传同一 prompt 可为后续小步，不阻塞本图验收）。

## Decisions

### D1. 扩展检测契约：可选 `prompt`

- `AssistDetector.predict(..., prompt: str | None = None)`；`AssistInferenceProvider.detect` 同参。
- Facade `run_suggest_image` / `SuggestImageIn` 增加可选 `prompt`。
- 路由：若 `xal_type == grounding_dino`（及约定别名），`prompt` 空则尝试 ` " . ".join(数据集启用类名)`；仍空则 `ValidationAppError`。
- 闭集后端忽略 `prompt`。
- **备选否决**：新建独立 `POST …/suggest-grounding`——增加分叉，采纳/批量路径重复；统一 suggest-image 更贴现网。

### D2. 本地引擎 `grounding_dino_onnx.py`

- `detector._backend_kind`：`xal_type=grounding_dino` → `grounding_dino`。
- 预处理 / 输出解码 **对齐 X-AnyLabeling `grounding_dino` ONNX**（以仓库内对照实现或官方导出说明为准；实现时把 I/O 形状写进模块注释）。
- 文本侧：使用与导出一致的 tokenizer（预期 Bert 词表）；词表/依赖缺失时失败可读，禁止空列表冒充「无目标」。
- 输出：`DetectBox`，`class_name` = 命中短语；Facade 现有 `class_map` 做名称匹配。
- 缓存：与其它 detector 一样 `lru_cache` 按路径；**prompt 不进模型权重缓存键**（每请求编码文本）。
- **备选**：仅 HTTP JSON 远程——可后做，不替代本 change 的 local runnable 目标。

### D3. 默认提示词格式

- 拼接：数据集（或项目）启用类别的展示名，英文句点分隔，两侧空格：`A . B . C`（GroundingDINO 常用）。
- UI：选中开放词汇模型时展示输入框并预填该串；用户可改；「用类别名重置」按钮可选。
- 前端用目录项 `xalType`（或等价字段）判断是否露出提示区；若列表 API 尚无该字段则补上（只读、非密钥）。

### D4. Presets / 目录

- 将纯 `grounding_dino` 单文件量化预设改为 `runnable: true`（实现落地后同步改 `presets.json`）。
- `grounding_sam2`、remote grounding 保持 `runnable: false`。
- 上传登记：超管选任务类型 `grounding_dino` 即可走同一后端。

### D5. 会话与性能

- 延续现有：HTTP 鉴权/读元数据后 `db.close()`，再读图与推理。
- Grounding 比 YOLO 慢：本图同步仍可接受；超时/OOM 记 `logger.exception`，API 可读失败。不在本 change 引入独立推理进程。

### D6. 批量预标

- P0：批量 job payload **可**带同一 `prompt`（有则透传 `run_suggest_image`）；UI 不强制做第二套批量提示编辑。
- 未带 prompt 时：若模型为 grounding，job 内用各类名默认拼接；失败则该张记失败统计，不整批假装成功。

## Risks / Trade-offs

| 风险 | 缓解 |
|------|------|
| ONNX I/O 与 XAL 版本不一致导致空框/错框 | 对照 XAL 版本钉死；单测用小图+固定 prompt；失败显式报错 |
| Bert/tokenizer 依赖体积与冷启动 | 文档写清依赖；可选惰性 import；词表随权重目录或包数据 |
| 中文类名 grounding 效果差 | 默认拼接用类名原文；指南提示可用英文别名改 prompt |
| 同步本图过慢占 worker | 保持单请求；后续再考虑异步本图（非本 change） |

## Migration Plan

1. 先合后端引擎 + API `prompt`（闭集无行为变化）。
2. 标 runnable、装预设、前端提示框。
3. 更新 `智能标注模型说明.md`：Grounding 从「高/未接」改为「已可用」。
4. 回滚：将 presets 改回 `runnable=false` 并禁用目录项即可；无 DB 强制迁移。

## Open Questions

- 具体量化包是否内嵌 text tower、是否另需 bert.onnx：实现时以所选 preset 文件实测为准，不改变「suggest-image + prompt」产品契约。

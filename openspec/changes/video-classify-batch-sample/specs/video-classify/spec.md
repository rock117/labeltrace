## ADDED Requirements

### Requirement: 采样帧数预估
系统 MUST 提供对指定数据集+视频下可入库段（`draft` 与 `failed`）的采样帧数预估 API。预估 MUST 基于视频显式元数据（`fps`，以及段时长；可用 `frame_count`/`duration_ms` 辅助），按每段 `frame_stride` 粗估；缺 `fps` 等以致无法估算时，该段 `estimated_frames` MUST 为 null，响应 MUST 标明整体是否可估。MUST NOT 用路径猜测或随意常数冒充帧数。

#### Scenario: 有 fps 时可估
- **GIVEN** 视频 `fps>0`，存在草稿段
- **WHEN** 请求 sample-estimate
- **THEN** 返回各段与合计的 `estimated_frames`（整数 ≥1 或段长为 0 时为 0）

#### Scenario: 无元数据不可估
- **GIVEN** 视频缺少可用 `fps`
- **WHEN** 请求 sample-estimate
- **THEN** 相关 `estimated_frames` 为 null，不假装有精确张数

### Requirement: 批量确认入库草稿段
系统 MUST 提供服务端范围接口：对指定 `dataset_id` + `video_asset_id` 下所有 `status∈{draft,failed}` 的分类段入队采样（每段既有 `video_classify_sample` job）。可选 body `frame_stride`：若提供，MUST 先写回这些段再入队。已 `ready` / `sampling` 的段 MUST 跳过且不报错整批失败。无草稿可入时 MUST 返回可读结果（enqueued=0）。MUST NOT 要求前端拼 segment id 列表。产品 UI MUST 提供「确认入库：全部草稿」主入口，并展示预估；单段入库可保留为次要。预估合计过大时 UI SHOULD 二次确认。

#### Scenario: 一键入队全部草稿
- **GIVEN** 同视频下有 3 段草稿、1 段已入库
- **WHEN** 用户触发确认入库全部草稿
- **THEN** 3 段进入 `sampling` 并各有 job；已入库段不变

#### Scenario: 无草稿
- **WHEN** 仅有已入库段时触发批量入库
- **THEN** enqueued=0，可读提示，不入队空 job

### Requirement: 草稿段时间轴端点可调
系统 MUST 允许对 `draft` / `failed` 分类段在时间轴上拖动起止端点以修改 `start_ms`/`end_ms`（经既有 PATCH）；MUST 拒绝与其它段重叠及非法区间。`ready` / `sampling` 段 MUST NOT 提供拖改。产品 MUST 露出可拖端点（勿仅靠悬停才发现）。

#### Scenario: 拖草稿终点
- **WHEN** 用户拖动草稿段右端点到更晚且不重叠的时刻并松开
- **THEN** 段 `end_ms` 更新为新值，列表与时间轴一致

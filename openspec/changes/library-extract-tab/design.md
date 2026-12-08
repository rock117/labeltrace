# Design: library-extract-tab

## Context

帧挂在抽帧任务下；项目级 `GET /projects/{id}/extract-jobs` 已有。缺库内聚合浏览与任务显示名。

## Decisions

1. **入口**：素材库内 Tab `browseKind=extract`，不与「素材库」侧栏并列。
2. **范围**：当前素材库**可见**视频上的抽帧任务（`library_assets` ∩ `video`），含失败/进行中；默认不限 status（与数据集「仅 succeeded」不同）。
3. **名称**：`name` VARCHAR(256) 可空；创建默认 `{视频文件名} · 每 N 帧|每 T ms`；空则 UI 回退视频名+参数；PATCH 改名（写角色）。
4. **选中态**：点任务 → 写入 `library.current.video = {视频, extractJobId}`（D12 子随父）；右侧复用候选帧审查。

## Risks

- 旧任务 name 空 → UI 回退展示即可，不必回填迁移。

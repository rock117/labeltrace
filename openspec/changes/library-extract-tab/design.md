# Design: library-extract-tab → 侧栏抽帧素材页

## Context

帧挂在抽帧任务下；项目级 `GET /projects/{id}/extract-jobs` 已有。库内 Tab 聚合浏览改为项目级侧栏页，避免与素材库视频/图片 Tab 并列双入口。

## Decisions

1. **入口**：侧栏「素材」→「素材库」下增加「素材(抽帧)」（`/extract-frames`）；**移除**素材库 `browseKind=extract` Tab。
2. **范围**：当前项目全部抽帧 frame；筛选 `library_id?`、`extract_job_id?`；分页 D14。
3. **来源素材库**：优先视频在 `library_assets` 的归属——若 `Asset.library_id` 仍有对应挂载则用它，否则最早 `(created_at, library_id)` 挂载行；视频无挂载再看帧自身。禁止路径猜测。筛选与展示用同一解析。
4. **API**：`GET /projects/{id}/extract-frames`；筛选选项复用 `libraries?flat=true` 与既有 `extract-jobs?library_id=`。
5. **名称**：`name` VARCHAR(256) 可空；创建默认 `{视频文件名} · 每 N 帧|每 T ms`；空则 UI 回退；PATCH 改名（写角色）。视频抽帧弹层保留审查/改名。
6. **工作区**：`library.browseKind` 仅 `video|image`；旧 `extract` 读入时回退 `video`。

## Risks

- 旧任务 name 空 → UI 回退展示即可，不必回填迁移。
- 视频多库挂载时展示单一来源库；与筛选一致，文档写清确定性规则。

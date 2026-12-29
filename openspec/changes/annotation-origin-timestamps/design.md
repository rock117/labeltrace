# Design

## Context

See proposal.md — Why。现状：保存标注时 `validate_shapes` 只保留几何与 `classId`，来源写不进 `shapes`。成员表用 `assist_accepted_at` / `assist_last_model_*` 表示「曾接受」。`annotations.rejected_at` 在交审时被清空；通过/提交都会改 `updated_at`。成员筛选在部分路径把 `rejected_at` 非空当成仍驳回。

约束：来源与时间必须是显式字段；不回填旧数据；不兼容旧「曾接受即整图自动」展示。

## Goals / Non-Goals

**Goals:**

- 每条几何可区分人工 / 自动（模型快照）/ 导入。
- 工作标注记下最近一次标注、通过、打回时间。
- 产品读写只认新字段。

**Non-Goals:**

- 不建审核历史表。
- 不把来源写入 YOLO txt。
- 不删除 `dataset_assets` 上旧「曾接受」列（可留空不用）；产品路径停止读写。
- 不回填已有 `shapes` 或旧版本快照。

## Decisions

### D1. 来源放在几何条目上，时间放在 annotations 行上

`shapes.items[]` 增加：

- `id`：UUID 字符串，条目稳定身份
- `origin`：`manual` | `assist` | `import`
- `assistModelId` / `assistModelName`：仅 `origin=assist` 时有值，接受当时快照

`annotations` 增加可空列：`annotated_at`、`annotated_by`、`approved_at`、`approved_by`。继续用已有 `rejected_at` / `rejected_by` / `reject_reason`，但交审/通过时 **不再清空**。

**为何不**只在成员表记最近模型：混合标注会丢框级真相。  
**为何不**新建 provenance 表：条目与几何同生命周期，放 JSON 即可随发版冻结。

校验器在规范化几何后透传并校验上述字段；未知 `origin` 拒绝。新写入缺 `id` 时由服务端生成。

### D2. 服务端裁定来源，客户端不能自封自动

PUT 工作标注：

1. 读出库内 items，按 `id` 建索引。
2. 请求条目若 `id` 命中库内：保留库内 `origin` 与模型快照，只接受几何/类别变化。
3. 否则视为新条：强制 `origin=manual`，忽略客户端传来的 `assist`。
4. 接受自动标注、导入、服务器加载：不走「新条=人工」，由对应写入路径盖章。

人手拖框、改类仍算原来源。删掉自动框再手画，新 `id` 为人工。

备选：信任客户端 `origin`。否决：可伪造。

### D3. 三个时间按状态推进写，打回字段保留

| 动作 | annotated_* | approved_* | rejected_* |
|---|---|---|---|
| 交审 → `in_review` | 更新为现在/当前用户 | 不改（可仍空） | 保留上次 |
| 提交 → `ready`（关审核或负责人免自审） | 更新 | 与标注时间同时写入 | 保留上次 |
| 通过 → `ready` | 不改 | 更新 | 保留上次 |
| 驳回 → `rejected` | 不改 | 不改 | 更新为现在/驳回人 |

「当前待改」只看 `status=rejected`。待办、成员筛选、胶片驳回桶一并改掉「`rejected_at` 非空即驳回」。

接受自动标注若尚无记录并落到交本张目标态，按上表写标注/通过时间；若只更新已有 shapes，仍更新 `annotated_at`（表示这次写入了工作区）。

### D4. 整图来源由当前几何派生，替换曾接受

派生规则：无记录 → 未标注；有记录无几何 → 无目标（可另显示最近来源若条目曾存在则无）；items 的 origin 去重后：单值映射人工/自动/导入，多值 → 混合。自动或混合时列出当前仍在的 `assistModelName` 去重。

成员列表：`has_assist_shapes` 替换 `assist_accepted`；筛选 `assist=accepted` 改为「当前含 assist 几何」，查询参数可改为 `assist=shapes` 或继续用 `accepted` 但语义按新规则。产品文案改为「含自动标注」。实现选 `assist=shapes`，避免旧「曾接受」语义残留。

旧行缺 `origin`：展示「来源未记录」，不读 `assist_accepted_at`。

### D5. 发版快照带上同一套字段

`manifest.entries[]` 的 `shapes` 原样冻结（已含来源）。另写入 `annotatedAt` / `approvedAt` / `rejectedAt` 及操作人。应用到工作区时写回 annotations 对应列与 shapes。旧快照缺字段就空着。

### D6. 其它写入路径

- 导入 / NDJSON / ingest 标签：`origin=import`，写标注时间；若直接 `ready` 则写通过时间。
- 视频分类采样写入的 classification：来自人工段则为 `manual`；若日后由模型写入再标 `assist`。
- 智能点选与检测模型同一套接受路径。

## Risks / Trade-offs

- [旧工作区来源空白] → 按用户要求不回填；界面写「来源未记录」。
- [前端漏传 id 导致自动框被改成人工] → 保存前 GET 已带 id；PUT 合并以服务端库内 id 为准；前端编辑不得丢 id。
- [rejected_at 不再清空后，旧筛选用非空判断] → 同步改成员筛选、待办与前端状态推断。
- [validate_shapes 丢字段] → 校验器显式透传来源字段，单测覆盖。

## Migration Plan

1. Alembic 只给 `annotations` 加四列，可空，不 UPDATE 旧行。
2. 部署后新保存/接受/导入按新契约写。
3. 回滚：降迁移删新列；JSONB 内多出的字段可被旧校验剥掉（旧代码本就不读它们）。

## Open Questions

- （无）审核流水账、按模型筛选、导出带来源均已排除在本变更外。

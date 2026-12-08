# Design

## Context

成员列表已有 `ann_status` / 来源 / 分配人筛选与 `status_counts`。AI 建议独立表；接受后写入 shapes，无「曾接受」字段。见 proposal Why。

## Goals / Non-Goals

**Goals:**

- 成员级显式 `assist_accepted_at`（接受建议时写入，不清空）
- 列表返回并筛选：`has_assist_suggestion`、`assist_accepted`；计数含 none/draft/in_review/ready/ready_empty + assist 两档
- 概况漏斗与图片筛选联动；全员可见

**Non-Goals:**

- shape 级 AI provenance
- 按角色分两套进度页
- 本次不重写成员列表「全表入内存再筛」（可顺带收紧，但不阻塞交付）

## Decisions

1. **曾接受 = `dataset_assets.assist_accepted_at` TIMESTAMPTZ 可空**  
   首次接受建议时 `func.now()`；拒绝不清除。备选计数列：时间戳更利于「是否曾」。

2. **有建议 = 存在未软删且 items 非空的 `assist_suggestions` 行**  
   与现有 suggestion-flags 一致；列表批量 LEFT/子查询，禁止 N+1。

3. **无目标 = status ready（含 submitted 归一）且 shapes.items 为空**  
   计入 `ready_empty`；筛选 `ann_status=ready_empty`。

4. **UI**  
   概况卡片点数字 → `detailTab=members` + 对应筛选项；角标：状态色 + AI 点（建议实心 / 曾接受空心或双态）。

## Risks / Trade-offs

- [历史已接受无标记] → 仅新接受起算；文档说明  
- [大集合成员全表加载] → 既有问题；计数与筛选仍在服务端逻辑内完成；后续可 SQL 化

## Migration Plan

1. Alembic 加列 + COMMENT  
2. 部署后旧成员 `assist_accepted_at` 空  
3. 回滚：忽略新列与新 query 参数

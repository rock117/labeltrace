# Tasks

## 1. 数据与接受路径

- [x] 1.1 `dataset_assets.assist_accepted_at` 可空 TIMESTAMPTZ + 表/列注释 + Alembic；模型与 D4 索引一致
- [x] 1.2 `accept_suggestions` 成功写入后设置该字段；pytest 覆盖接受后非空

## 2. 成员列表 API

- [x] 2.1 扩展 Out / status_counts（ready_empty、has_assist_suggestion、assist_accepted）；query：`assist=suggestion|accepted`、`ann_status=ready_empty`
- [x] 2.2 批量解析建议存在性；禁止按成员 N+1；单测筛选与计数

## 3. 前端

- [x] 3.1 DatasetsPage 概况漏斗 + 点数字跳图片筛选；图片筛选项与角标；review_mode 控制待审展示
- [x] 3.2 types 与成员请求参数对齐；相关手工/单测路径绿

## Workflow follow-up

- Archive after review

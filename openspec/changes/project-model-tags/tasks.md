# Tasks

## 1. 表结构

- [x] 1.1 新增 `backend/app/models/ml_model_tag.py`（一文件一表，主键/索引/外键/软删注释齐全），并在 `models/__init__.py` 注册；核对模块可 import 且表名 `ml_model_tags`
- [x] 1.2 更新 `tags`、`ml_models` 表注释（共用词表；`ml_model_tags` 引用）；Alembic 建表并 `COMMENT ON`，revises `20261226_0065`；`alembic upgrade head` 成功
- [x] 1.3 在 bootstrap `design.md` D4 文件索引补上 `ml_model_tag.py` → `ml_model_tags`；后台 `_LABELS` 增加 `ml_model_tags`；超管数据行能列出该表

## 2. 词表用量与删除

- [x] 2.1 标签列表返回 `model_count`；pytest：挂模型后 `model_count` 增加，按该标签筛数据集/素材仍不看 `ml_model_tags`
- [x] 2.2 删除标签同一事务软删 `ml_model_tags` 未删行（含已删模型上的行）；pytest：有模型挂载删除后模型挂载为已删、词表列表不再出现、模型仍在
- [x] 2.3 恢复已删 `tags` 行不恢复模型挂载；pytest：恢复后词表可见，原模型 GET tags 不含该标签

## 3. 模型挂载与筛选 API

- [x] 3.1 实现 `GET/PUT /models/{id}/tags`（覆盖写入复用现有差量逻辑；写权限仅负责人）；pytest：挂两个标签、覆盖成一个、非法 tag id 返回 4xx 且集合不变、标注员 PUT 被拒
- [x] 3.2 模型列表与详情带 `tags`；列表支持重复 `tag_ids` 并集且只查 `ml_model_tags`，筛选在分页前完成；pytest：数据集挂了同名标签但模型未挂时筛模型不命中；非法 `tag_ids` 返回 4xx；`total` 为筛选后数量
- [x] 3.3 导入或训练登记的新模型 GET tags 为空；pytest：数据集已挂标签时训练/登记后模型标签仍为空

## 4. 前端

- [x] 4.1 `TagsPage` 增加模型数列；有挂载时删除弹层用量含「模型 K」；浏览器走通模型数列与解绑并删除后模型芯片消失
- [x] 4.2 `ModelsPage` 用 `lt-list-toolbar` 按标签筛选，URL 可重复 `tag`；筛空与「尚无模型」空态可区分；改筛选回到第 0 页；拷贝带 `tag` 的列表 URL 能复现筛选
- [x] 4.3 列表展示标签芯片；仅负责人可覆盖编辑，标注员/只读无写入口；行操作使用 `lt-table-actions`

## 5. 文档与贯通验收

- [x] 5.1 更新 `docs/guides/概念与关系.md` 与 `docs/guides/数据集从上传到发版.md`：词表可挂项目模型、训练不自动打标、标签页分列模型数；同步 bootstrap `specs/asset-tags`、`specs/project-models` 与 `design.md` 标签 API 表；按文档能完成给模型打标签与筛选
- [x] 5.2 贯通：同一标签挂数据集与模型 → 两类列表各自筛选互不串 → 解绑并删除后两边芯片消失 → 后台恢复词表后模型仍不自动挂回；相关 pytest 通过

## Workflow follow-up

- 规划评审通过后再 apply 实现
- 验收后再 archive

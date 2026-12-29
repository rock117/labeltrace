# Tasks

## 1. 表结构

- [x] 1.1 新增 `backend/app/models/dataset_tag.py`（一文件一表，主键/索引/外键/软删注释齐全），并在 `models/__init__.py` 注册；核对模块可 import 且表名 `dataset_tags`
- [x] 1.2 更新 `tags`、`datasets` 表注释（共用词表；`dataset_tags` 引用）；Alembic 建表并 `COMMENT ON`，revises `20261215_0063`；`alembic upgrade head` 成功
- [x] 1.3 在 bootstrap `design.md` D4 文件索引补上 `dataset_tag.py` → `dataset_tags`；后台 `_LABELS` 增加 `dataset_tags`；超管数据行能列出该表

## 2. 词表与删除 API

- [x] 2.1 标签列表返回 `dataset_count` 与既有 `asset_count`；pytest：挂数据集后 `dataset_count` 增加，素材搜索筛标签仍只看 `asset_tags`
- [x] 2.2 删除标签同一事务软删 `asset_tags` 与 `dataset_tags` 未删行再软删词表；创建/改名/删除写审计；pytest：有挂载删除后两边挂载均为已删、词表列表不再出现、存在 `tag.delete` 审计
- [x] 2.3 恢复已删 `tags` 行不恢复挂载；pytest：恢复后词表可见，原数据集/素材 GET tags 不含该标签；同名未删冲突仍拒绝

## 3. 数据集挂载与筛选 API

- [x] 3.1 实现 `GET/PUT /datasets/{id}/tags`（覆盖写入复用素材挂载差量逻辑）；pytest：挂两个标签、覆盖成一个、非法 tag id 返回 4xx 且集合不变
- [x] 3.2 `GET /projects/{id}/datasets` 与详情带 `tags`；列表支持重复 `tag_ids` 并集且只查 `dataset_tags`；pytest：素材挂了同名标签但数据集未挂时，按该标签筛数据集不命中；非法 `tag_ids` 返回 4xx

## 4. 前端

- [x] 4.1 `TagsPage` 分列数据集数/素材数；无挂载确认删除，有挂载弹层展示用量且主按钮为「解绑并删除」；删除中状态只绑该行按钮；浏览器走通无挂载删除与解绑并删除
- [x] 4.2 `DatasetsPage` 列表用 `lt-list-toolbar` 按标签筛选，URL 可重复 `tag`；筛空与「暂无数据集」空态可区分；拷贝带 `tag` 的列表 URL 能复现筛选
- [x] 4.3 列表/详情展示标签芯片；写权限可覆盖编辑数据集标签，只读无写入口；打开/返回详情保留 `tag` query，`?dataset=` 深链仍可用

## 5. 文档与贯通验收

- [x] 5.1 更新 `docs/guides/概念与关系.md` 与 `docs/guides/数据集从上传到发版.md`：词表可挂数据集与素材、标签页分列用量、解绑并删除；按文档能完成打数据集标签与筛选
- [x] 5.2 贯通：同一标签挂数据集与素材 → 两类列表各自筛选互不串 → 解绑并删除后两边芯片消失 → 后台恢复词表后两边仍不自动挂回；相关 pytest 通过

## Workflow follow-up

- 规划评审通过后再 apply 实现
- 验收后再 archive

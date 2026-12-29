# Tasks

## 1. 表结构与校验

- [x] 1.1 更新 `annotations` 模型：增加可空 `annotated_at`/`annotated_by`/`approved_at`/`approved_by`，表注释与字段注释写明最近一次语义；Alembic 加列并 `COMMENT ON`，不回填旧行；`alembic upgrade head` 成功
- [x] 1.2 `validate_shapes` 透传并校验 `id`/`origin`/`assistModelId`/`assistModelName`；未知 `origin` 拒绝；pytest：合法来源读写一致，非法 origin 4xx
- [x] 1.3 PUT 按库内 `id` 保留原来源，新条强制 `manual`；pytest：伪造 `origin=assist` 的新条落库为 `manual`；改已有 assist 框几何后来源仍为 `assist`

## 2. 状态推进与时间

- [x] 2.1 交审/提交/通过/驳回及批量路径按 design D3 写三个时间；交审不再清空 `rejected_*`；pytest：关审核提交同时有标注与通过时间；开审核交审只有标注时间；通过有通过时间；再交审后仍能读到上次打回时间
- [x] 2.2 成员筛选、待办、胶片驳回判断改为只看 `status=rejected`；pytest：曾打回但已再交审的成员不出现在驳回待改桶

## 3. 自动标注、导入与发版

- [x] 3.1 接受自动标注写入 `origin=assist` 与模型快照并更新标注时间；停止用成员「曾接受」列做产品判断；pytest：接受后 GET 带模型名，拒绝建议不改已有几何来源
- [x] 3.2 YOLO/NDJSON 导入与服务器加载标签写入 `origin=import` 与标注/通过时间；pytest：导入后几何来源为 `import`
- [x] 3.3 发版 manifest 冻结几何来源与三个时间；应用到工作区写回；pytest：发版后改工作区不影响版本快照中的来源与时间；应用后工作区恢复快照来源
- [x] 3.4 视频分类采样写入的 classification 标 `origin=manual`；pytest 或可观察：采样后 GET 来源为人工

## 4. 列表、筛选与 UI

- [x] 4.1 成员列表返回 `has_assist_shapes`，计数与筛选「含自动标注」只看当前几何；不再返回/按 `assist_accepted` 筛；pytest：接受后筛选命中，删光 assist 几何后不再命中
- [x] 4.2 标注台与数据集图片详情展示整图来源、模型名、三个时间；缺字段显示「来源未记录」；浏览器走通：手动画 → 接受自动 → 补画成混合，详情来源正确
- [x] 4.3 概况漏斗与图片筛选文案改为「含自动标注」；浏览器点该计数进入对应筛选

## 5. 文档与贯通

- [x] 5.1 更新 `docs/guides/概念与关系.md` 与 `docs/guides/数据集从上传到发版.md`：框级来源、三个时间、含自动标注筛选；按文档能在详情看到来源与时间
- [x] 5.2 贯通：人工提交 → 开审核交审/通过/打回再交审（打回时间仍在）→ 接受模型 A 再手补一框显示混合 → 发版只读仍见来源与时间；相关 pytest 通过

## Workflow follow-up

- 规划评审通过后再 apply 实现
- 验收后再 archive

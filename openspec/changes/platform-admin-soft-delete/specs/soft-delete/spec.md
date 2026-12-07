# Spec Delta

## Purpose

每张业务表都能软删除并恢复。前台只看到未删除的行，前台上的删除只把删除标记置上，不把行从数据库抹掉。

## ADDED Requirements

### Requirement: 全表软删除标记
`backend/app/models/` 中每一张表 MUST 有 `is_deleted`（`0` 未删除，`1` 已删除，默认 `0`）、可空的删除时间与删除人。新建行 MUST 为 `0` 且删除时间与删除人为空。

#### Scenario: 新行未删除
- **WHEN** 系统新建任意一张表的一行
- **THEN** 该行 `is_deleted` 为 `0`，删除时间与删除人为空

### Requirement: 前台只返回未删除行
项目页面使用的列表、详情、搜索、统计与任务领取 MUST 只包含 `is_deleted = 0` 的行。连接查询里的每一张表都 MUST 套用该条件。按 id 读取已软删行 MUST 返回 404。

#### Scenario: 列表隐藏已软删行
- **WHEN** 成员打开任一项目列表或搜索
- **THEN** 结果里没有 `is_deleted = 1` 的行，总数也不计入它们

#### Scenario: 打开已软删 id
- **WHEN** 成员按 id 请求一条已软删的记录
- **THEN** 系统返回 404

### Requirement: 前台删除只做软删除
前台的删除 MUST 只把该次操作原本会去掉的行写成 `is_deleted = 1`，并写入删除时间与删除人。MUST NOT 执行物理 `DELETE`，MUST NOT 删除 BlobStore 对象或服务器入库源文件，MUST NOT 依赖数据库级联改其他行。原先会拒绝的删除 MUST 仍然拒绝，且该行保持 `is_deleted = 0`。

#### Scenario: 删除未引用素材
- **WHEN** 有写权限的成员删除尚未加入数据集、也未出现在已发版本中的图或帧
- **THEN** 该素材 `is_deleted` 为 `1`，文件仍在，源目录不变，素材库列表不再显示它

#### Scenario: 仍被引用时拒绝
- **WHEN** 成员删除仍属于某未删除数据集、或仍出现在某未删除已发版本中的素材
- **THEN** 系统拒绝，该素材 `is_deleted` 仍为 `0`

#### Scenario: 标注台删除检测框
- **WHEN** 标注员在标注台删除一个检测框并保存
- **THEN** 该形状从标注内容中消失，`annotations` 行的 `is_deleted` 仍为 `0`

### Requirement: 软删除可恢复
把 `is_deleted` 从 `1` 改回 `0` 时 MUST 清空删除时间与删除人，该行重新出现在前台。恢复后若与另一条 `is_deleted = 0` 的行违反名称唯一，MUST 拒绝恢复并保持 `1`。未删除行之间的名称唯一 MUST 仍然成立；已软删行 MUST NOT 占用这个名称。

#### Scenario: 恢复后重新可见
- **WHEN** 一条已软删的标签被恢复
- **THEN** 它的 `is_deleted` 为 `0`，标签列表再次显示它

#### Scenario: 同名未删标签占着名称
- **WHEN** 已软删的标签「夜班」要恢复，但项目里另有未删除的「夜班」
- **THEN** 系统拒绝恢复，已软删的那条保持 `is_deleted = 1`

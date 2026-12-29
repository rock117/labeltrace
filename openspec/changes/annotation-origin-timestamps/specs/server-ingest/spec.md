# Spec Delta

## ADDED Requirements

### Requirement: 加载标签来源为导入
服务器加载 YOLO 根并写入工作区标注时，每条几何 MUST 标为 `origin=import`，并写入该成员标注时间。加载结果直接就绪时 MUST 同时写入通过时间。再次加载覆盖工作区标注时 MUST 按新标签重写来源与标注时间，MUST NOT 改已发版本快照。

#### Scenario: 加载已标注目录记为导入标注
- **WHEN** 负责人成功加载含标签的 YOLO 目录到数据集
- **THEN** 写入的工作区几何 `origin` 为 `import`，并有标注时间

# Spec Delta

## ADDED Requirements

### Requirement: 导入标注来源为导入
YOLO zip 与 NDJSON 导入写入的每条工作区几何 MUST 标为 `origin=import`，并写入该成员标注时间。导入结果直接就绪时 MUST 同时写入通过时间。MUST NOT 把导入几何标成 `manual` 或 `assist`。

#### Scenario: 导入检测框记为导入标注
- **WHEN** 用户成功导入含检测框的 YOLO zip
- **THEN** 对应成员工作区几何 `origin` 均为 `import`，详情显示「导入标注」，并有标注时间

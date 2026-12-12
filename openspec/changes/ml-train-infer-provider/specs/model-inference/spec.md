## MODIFIED Requirements

### Requirement: 推测执行可插拔（Provider）
系统 SHALL 通过 `InferProvider`（历史名 InferExecutor）执行推测。创建 Inference Run 时 MUST 冻结 **provider id**（存于字段 `executor`）。多种 Provider MUST 可并存；全局默认仅兜底。Provider id MUST NOT 为笼统的 `http` / `external`。除 `mock` 外本阶段 MAY 仅接口占位；调用未实现 Provider 时 MUST 可读失败，MUST NOT 假装写出正式 prediction 成功结果。

#### Scenario: mock 推测仍可用
- **WHEN** 用户以 `mock` 创建推测 Run
- **THEN** 仍写入 `prediction_items` 供只读展示，不改工作区标注

#### Scenario: 具名远程未实现
- **WHEN** provider id 为具名远程且仅注册为占位
- **THEN** Job/请求失败并说明尚未实现；MUST NOT 写入假成功 metrics 冒充远程结果（mock 除外）

## MODIFIED Requirements

### Requirement: 工作区与版本浏览分离
默认标注台绑定**数据集工作区**（实时可编辑）。按版本打开时 MUST 进入只读快照模式，展示该版本冻结的 shapes，不得写入工作区标注接口或改写版本快照。

整图 `classification` 在 image/frame 成员上允许同一资产多条（多标签）。**视频时间段分类**（见 capability `video-classify`）与此对齐：段上可多类（`classIds`），采样后按各类各写一条 classification；不得把 video 资产当作检测框或时间轴 track 的画布对象。

#### Scenario: 工作区可编辑
- **WHEN** 用户从数据集进入标注台（未指定版本）
- **THEN** 可保存/提交工作标注，顶栏或等价位置标明工作区

#### Scenario: 版本模式只读
- **WHEN** 用户从版本列表打开某版本浏览
- **THEN** 画布与列表展示该版本快照标注，保存/提交入口不可用（或不可写）

#### Scenario: 视频段分类不进入检测标注台
- **WHEN** 用户需要为视频时间段指定分类标签
- **THEN** 使用视频分类工作台，而不是在检测框标注台对 video 落笔

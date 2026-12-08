# Spec Delta: library-extract-browse

## ADDED Requirements

### Requirement: 素材库抽帧 Tab
素材库目录浏览 MUST 提供与「视频」「图片」并列的 **抽帧** 视图。该视图 SHALL 分页列出当前素材库可见视频上的抽帧任务（含进行中/失败/成功），点选任务后 MUST 在同页展示该任务候选帧审查（分页、可删未入集帧等既有行为）。frame MUST NOT 出现在视频/图片主列表。

#### Scenario: 打开抽帧 Tab 见本库任务
- **WHEN** 用户在某素材库切换到抽帧视图
- **THEN** 可见该库视频上的抽帧任务列表（分页），无需先点开单个视频弹层

#### Scenario: 点任务审查帧
- **WHEN** 用户在抽帧 Tab 选中某任务
- **THEN** 同页展示该任务候选帧，按时间升序分页

### Requirement: 抽帧任务可命名
每个抽帧任务 MUST 有可选显示名 `name`。创建任务时系统 SHALL 写入可读默认名（至少含源视频文件名与抽帧参数摘要）。写权限用户 MUST 能改名；列表与数据集「从抽帧加入」SHALL 优先展示该名称（空则回退视频名+参数）。

#### Scenario: 创建带默认名
- **WHEN** 用户对视频提交抽帧
- **THEN** 新任务带非空默认显示名

#### Scenario: 改名
- **WHEN** 用户将某抽帧任务改名为自定义文案
- **THEN** 后续列表展示新名称

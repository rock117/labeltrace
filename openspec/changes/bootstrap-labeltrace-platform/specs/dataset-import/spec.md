# Spec Delta

## Purpose

支持导入已有 YOLO 训练包（按 **任务类型**，对应 Ultralytics `task`；API 字段暂为 `profile`；与侧栏「后台任务」Job、管理端模型「任务类型」xal_type 不同），在无采集目录血缘的情况下创建或填充数据集、成员划分与标注；导入图默认仅数据集侧可见。

## ADDED Requirements

### Requirement: 导入 YOLO 数据集包
系统 SHALL 以 **zip** 形式接受 YOLO 数据包（multipart 上传；含图像、labels 与 `data.yaml`；`classify` 为 ImageFolder 目录布局），并创建或填充目标数据集的成员划分与工作标注。导入前产品 UI MUST **强制用户显式选择**任务类型之一：`detect`（`rect`）、`segment`（`polygon`）、`obb`、`pose`（`keypoint`）、`classify`（`classification`）；未选不得开始上传。API MUST 携带 `profile`；缺省 MUST 拒绝（4xx）。任务类型决定 label 行如何解析；解析任一标签行失败（列数/数值/类别下标不符等）时 MUST **立即失败**整次导入（后台任务 status=failed，带可读错误），MUST NOT 跳过坏行或截断多列冒充其它几何继续成功。类别按 `data.yaml` 的 `names` 顺序处理：项目词表中已有同名类别则复用其 id，否则在项目词表中新建；空目标集按该顺序**替换**启用列表，非空目标集则**合并**启用（保留原有启用类）；不删除词表中未被本次启用的其它类别。检测类任务的标注行数字下标映射为对应类别的 `classId`；`classify` 按类目录名映射（可与导出时的安全化目录名对齐）。导入成功后目标数据集的 `enabled_annotation_types` MUST 至少包含该任务类型对应类型。导入写入的每条工作区几何 MUST 标为 `origin=import`，并写入标注时间；直接就绪时 MUST 同时写入通过时间。支持导入到**新建数据集**或**已有数据集**（含非空）：非空时 MUST **追加**成员（内容哈希去重；已是成员则更新划分与工作标注）；类别 MUST 合并启用（不撤掉集内原有启用类）；标注类型 MUST 至少并入本次任务类型。导入为异步后台任务，完成后可查询状态与 stats（含所用任务类型）。笔刷 `mask` 本阶段不进入导入任务类型。

约定结构（与对应导出任务类型一致）：根目录 `data.yaml`；

- **detect / segment / obb / pose**：`train|val|test/images` 与对应 `labels`（同 stem 的 `.txt`；可空负样本）
- **classify**：ImageFolder 式 `train|val|test/{className}/…`（可选中间层 `images/`）；无标签图在 `_unlabeled`；同图多类目录 → 多条 `classification`

| 任务类型 | label / 目录 |
|------|----------|
| `detect` | `cls cx cy w h`（归一化） |
| `segment` | `cls x1 y1 x2 y2 …`（归一化多边形顶点） |
| `obb` | `cls x1 y1 x2 y2 x3 y3 x4 y4`（归一化四角） |
| `pose` | `cls cx cy w h` + `kx ky v`×N（`data.yaml` 的 `kpt_shape: [N, 3]`；缺省则按行宽推断） |
| `classify` | 类目录名 → `type=classification` + `classId`（`_unlabeled` 无标签） |

#### Scenario: 导入前必须选择任务类型
- **WHEN** 用户未选择任务类型
- **THEN** 产品 UI 不得开始选择/上传 zip
- **WHEN** API 请求未带 `profile`
- **THEN** 系统拒绝（4xx）

#### Scenario: 标签解析失败则整包失败
- **WHEN** 用户以 `detect` 任务类型导入含多边形多列 label 的包
- **THEN** 导入任务失败（failed），错误说明无法解析该行；不得以空标注或截断框成功入库

#### Scenario: 导入新建数据集
- **WHEN** 用户显式选择 `detect` 任务类型并上传合法 YOLO zip、指定新建数据集名称
- **THEN** 系统创建数据集，按包内类别名复用或新建项目类别并按该顺序启用，将包内图像与标签变为数据集成员及对应标注（标注 status=submitted，几何 `classId` 为对应项目类别，每条 `origin=import`，并有标注时间），并启用 `rect`

#### Scenario: 按 segment 任务类型导入多边形
- **WHEN** 用户以 `segment` 任务类型上传含多边形 label 的合法 YOLO zip
- **THEN** 工作区标注 items 为 `type=polygon`，数据集启用类型含 `polygon`

#### Scenario: 按 obb / pose 任务类型导入
- **WHEN** 用户分别以 `obb` 或 `pose` 任务类型上传对应格式的合法 YOLO zip
- **THEN** 标注分别为 `type=obb` 或 `type=keypoint`，并启用对应类型

#### Scenario: 按 classify 任务类型导入整图分类
- **WHEN** 用户以 `classify` 任务类型上传 ImageFolder 式合法 YOLO zip（含类目录与可选 `_unlabeled`）
- **THEN** 工作区标注 items 为 `type=classification`（无标签图可为空 items），数据集启用类型含 `classification`

#### Scenario: 非法包结构被拒绝
- **WHEN** 用户上传缺少必要类别配置或无法解析的 zip
- **THEN** 系统拒绝导入并说明原因
### Requirement: 导入素材默认不在素材库展示
由导入创建的素材 SHALL 标记为非素材库可见（`library_visible = false`）；素材库默认目录浏览 MUST NOT 列出这些素材，但数据集成员列表与标注台 MUST 可访问其内容。

#### Scenario: 素材库默认看不到导入图
- **WHEN** 导入完成后用户打开素材库某普通目录列表
- **THEN** 列表中不出现本次导入产生的、仍为非库可见的素材

#### Scenario: 数据集内可见导入图
- **WHEN** 用户打开刚导入的数据集成员列表
- **THEN** 可以看到导入的图像并可打开标注

### Requirement: 导入来源可追溯
每次成功导入 SHALL 留下导入记录（时间、操作者、包标识或文件名、目标数据集），供血缘查询。

#### Scenario: 查询导入来源
- **WHEN** 用户查看由导入产生的素材或数据集的来源信息
- **THEN** 可获知该导入记录的基本信息（至少含时间与目标数据集）

### Requirement: 导入与内容去重
导入时系统 SHALL 按内容哈希去重：若项目内已存在相同哈希的素材，MUST 复用该素材并建立数据集引用，不得无故再存一份二进制。

#### Scenario: 导入遇到已有哈希
- **WHEN** 包内某图的内容哈希与项目中已有素材相同
- **THEN** 数据集引用已有素材，且不新增重复对象文件

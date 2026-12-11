# AnnoHub 素材迁移到 LabelTrace

把同机 AnnoHub（默认 `http://172.21.15.36:18789`）中的素材库图片集迁入 LabelTrace。本文以实测素材 **`assets/545?folder_id=68`** 为样例；其它 `image_folder` 可按同一套路替换 id / 路径。

相关：LabelTrace 服务器部署见 [服务器部署](./服务器部署.md)；YOLO 导入见 [数据集从上传到发版](./数据集从上传到发版.md)。

## 目录

1. [结论速览](#结论速览)
2. [源与目标对照](#源与目标对照)
3. [样例：asset 545](#样例asset-545)
4. [迁移方案选择](#迁移方案选择)
5. [方案 A：仅迁移图片（无标注）](#方案-a仅迁移图片无标注)
6. [方案 B：图片 + 分割标注 + train/val（推荐完整迁移）](#方案-b图片--分割标注--trainval推荐完整迁移)
7. [方案 C：API/脚本逐条写入（兜底）](#方案-capi脚本逐条写入兜底)
8. [权限与硬链接前提](#权限与硬链接前提)
9. [验收清单](#验收清单)
10. [不在范围内](#不在范围内)
11. [相关接口与路径](#相关接口与路径)

---

## 结论速览

| 项 | 说明 |
|----|------|
| 同机 | AnnoHub 与 LabelTrace 在同一台机（例：`172.21.15.36`），盘符同为 `/`（ext4）→ **可硬链接**，不必下载再上传 |
| 盘上有图 | `image_folder` 落在 `annohub/data/assets/<sha256>/items/{train,val}/images/` |
| 盘上无 YOLO labels | 多边形在 AnnoHub **数据库 / API** 中；不能直接对「仅有 images」目录做 LabelTrace「服务器 YOLO 加载」 |
| 推荐完整迁移 | 先 **导出 YOLO-seg 包**（补 `labels/` + `data.yaml`）→ 再 LabelTrace **从服务器加载 YOLO**（`segment`） |
| 难度 | 仅图：低；图+标注+划分：中（一次导出脚本 + 现成导入） |

---

## 源与目标对照

| 概念 | AnnoHub | LabelTrace |
|------|---------|------------|
| 组织 | `asset_folders` + `assets`（`kind=image_folder`） | 项目 → 素材库 / 数据集 |
| 图片集 | 一个 `Asset`（多 `AssetItem`） | 数据集成员（每张一个 `Asset`）或先入库再加入数据集 |
| 划分 | item 的 split / `rel_path` 前缀 `train|val|test` | 数据集成员 `split`；发版可「保留工作区划分」 |
| 分割标注 | item.annotations：`task_type=seg`，`geometry.points` | 工作区 shapes：`type=polygon` + `classId` |
| 类别 | 标注 `label` 字符串（例：`electric_pen`） | 项目 YOLO 类别词表 → 数据集启用 |
| 审核 | `review_status`（如 approved） | 工作标注 `status`：建议导入后直接 `ready` |
| 二进制 | 优先硬链到 `data/assets/...` | BlobStore（`BLOB_LOCAL_ROOT`，模式 B 常为 `…/labeltrace/backend/data/blobs`） |

---

## 样例：asset 545

| 字段 | 值 |
|------|-----|
| 页面 | `http://172.21.15.36:18789/assets/545?folder_id=68` |
| 名称 | 验电笔分割_1209（v3增强·640） |
| `kind` | `image_folder` |
| `folder_id` | `68`（面包屑：验电笔数据集） |
| 规模 | **3535** 张（train 3264 / val 271 / test 0） |
| 任务 | YOLO **seg**，类名 **`electric_pen`** |
| 盘上路径 | `/home/cygy/radxa_train_space/annohub/data/assets/26b568c1a337e1c81074e2ff371f52b3a28a742d23737bd86ab52551d28d6373` |
| 目录形态 | 仅有 `items/train/images`、`items/val/images`（**无** `labels/`、**无** 根级 `data.yaml`） |

查路径（服务器）：

```bash
# 需能读 AnnoHub SQLite
sqlite3 /home/cygy/radxa_train_space/annohub/dataset/annohub.db \
  "SELECT id,name,kind,path,folder_id FROM assets WHERE id=545;"
```

或 API（Basic 认证，账号向维护者索取）：

```bash
curl -sS -u 'admin:***' "http://127.0.0.1:18789/api/v1/assets/545" | jq '{id,name,kind,folder_id,meta,path}'
curl -sS -u 'admin:***' "http://127.0.0.1:18789/api/v1/assets/545/items?page=1&page_size=2" | jq '.total,.items[0].rel_path,.items[0].annotations[0].task_type'
```

---

## 迁移方案选择

```text
只要图？ ──是──► 方案 A（硬链/入库 images）
   │
   否（要标注 + 划分）
   ▼
能写临时 YOLO 树（labels + data.yaml）？
   │
   是 ──► 方案 B（导出 YOLO-seg → LabelTrace 服务器加载）★推荐
   │
   否 ──► 方案 C（脚本：读 API + 写 LabelTrace 标注）
```

---

## 方案 A：仅迁移图片（无标注）

适合重标或只要素材库浏览。

1. LabelTrace：建/选 **项目**、**素材库**（或空数据集）。
2. 保证 `INGEST_ALLOW_ROOTS` 包含 `/home/cygy`（模式 B 的 `.env` / compose 已常含此项）。
3. 使用「从服务器目录加载」类能力，指向例如：  
   `…/26b568…/items/train/images` 与 `…/items/val/images`  
   （或先在同盘拼一个扁平/树形目录再加载）。
4. 若进数据集：素材库加入数据集；划分需另设或后续用方案 B。

**注意**：不会带上 AnnoHub 里的多边形。

---

## 方案 B：图片 + 分割标注 + train/val（推荐完整迁移）

### B1. 导出标准 YOLO-seg 目录

在**可写、且与 Blob 同文件系统**的位置生成包（建议不要改坏 AnnoHub 原 `data/assets` 只读约定；可拷贝硬链或写到 `labeltrace` 下工作目录）：

目标结构示例：

```text
/home/jrx/hzk/labeltrace/backend/data/ingest/annohub-545-yolo/
  data.yaml
  train/images/   ← 可与源 images 硬链
  train/labels/   ← 由 annotations 生成的 YOLO-seg txt
  val/images/
  val/labels/
```

`data.yaml` 示例：

```yaml
path: .
train: train/images
val: val/images
names:
  0: electric_pen
task: segment
```

导出逻辑（脚本待实现时可按此契约）：

1. 分页 `GET /api/v1/assets/{id}/items`（或读 SQLite `asset_items` + 标注表）。
2. 按 `rel_path` / split 归入 train|val|test。
3. 每张图：源文件 → 目标 `images/`（`ln` 硬链优先，失败再拷贝）。
4. 每条 `task_type=seg` 且含 `geometry.points`：归一化为 YOLO-seg 行  
   `class_index x1 y1 x2 y2 …`（点坐标 ÷ width/height；与 Ultralytics segment 约定一致）。
5. 无标注图：可写空 `labels/*.txt`（负样本）或跳过（与产品导入策略对齐；LabelTrace YOLO 导入对检测类空 label 有约定，分割按实现为准）。
6. 类别名 → 稳定下标（本样例仅 `electric_pen` → `0`）。

### B2. LabelTrace 导入

1. 打开目标项目 → **数据集** → **导入** → **从服务器加载 YOLO**（或等价入口）。
2. **任务类型**选 **segment**（多边形）。
3. 路径填导出根目录（含 `data.yaml` 的那一层），须在白名单内。
4. 导入完成后：检查类别启用、`polygon` 已启用、成员数 ≈ 3535、划分 train/val。
5. 发版时选 **保留工作区已有划分**，避免随机重划冲掉 train/val。

### B3. 状态建议

AnnoHub 中 `review_status=approved` 的标注，导入后工作区状态宜为 **`ready`**（可发版），无需再「提交全部」。

---

## 方案 C：API/脚本逐条写入（兜底）

当不便落 YOLO 文件时：

1. LabelTrace：项目、类别 `electric_pen`、数据集启用 `polygon`。
2. 对每张 item：硬链/上传图 → 成为数据集成员 → `PUT/PATCH` 工作区标注（`polygon` points + `classId`）→ 设 `split`、`status=ready`。
3. 必须用**服务端批量/范围**或后台任务，禁止前端分页拼 3535 次无节制请求撑爆浏览器；优先 Job。

成本高于方案 B，仅在无法写盘或格式特殊时使用。

---

## 权限与硬链接前提

| 检查项 | 说明 |
|--------|------|
| 同文件系统 | `df -T` 源目录与 `BLOB_LOCAL_ROOT` 设备号一致（本机样例均为 `/dev/sda2`） |
| `INGEST_ALLOW_ROOTS` | 含 `/home/cygy`（及导出目录父路径） |
| 读权限 | LabelTrace API 进程用户（模式 B 常为 `jrx`）能读 AnnoHub `data/assets`；硬链还受 `fs.protected_hardlinks` 影响，属主不一致时可能需 root 或先拷到本用户目录再链 |
| 勿改源 | AnnoHub 约定源数据只读；导出应写到 LabelTrace ingest 工作区，对源文件只 `ln`/`读` |

LabelTrace 模式 B 部署与 `BLOB_LOCAL_ROOT` 见 [服务器部署](./服务器部署.md)。

---

## 验收清单

- [ ] 成员总数与 AnnoHub `meta.items_total`（545 → 3535）一致或可解释差值（去重/跳过）
- [ ] train/val 数量接近 3264 / 271
- [ ] 标注台抽查：多边形与 AnnoHub 目视重合，`electric_pen` 类正确
- [ ] 无标注/负样本策略符合预期
- [ ] 发版快照划分与导入一致（若要求保留 split）
- [ ] 源 AnnoHub 目录未被改写、删除

---

## 不在范围内

除非另行立项，否则默认**不迁移**：

- AnnoHub 认领 / 样本集 / 项目绑定
- 视频区间标注、抽帧帧状态
- Agent 导入任务、训练 run、模型产物
- 文件夹树 1:1 镜像（只需在 LabelTrace 建清晰的库/集即可）

---

## 相关接口与路径

**AnnoHub**

| 用途 | 接口 / 路径 |
|------|-------------|
| 素材详情 | `GET /api/v1/assets/{id}` |
| 图片分页（含标注） | `GET /api/v1/assets/{id}/items?page=&page_size=` |
| 文件夹 | `GET /api/v1/asset-folders?parent_id=` |
| 库文件 | `…/annohub/dataset/annohub.db` |
| 资源根 | `…/annohub/data/assets/` |

**LabelTrace**

| 用途 | 说明 |
|------|------|
| 服务器 YOLO 加载 | 数据集导入；`profile`/`任务类型` = segment |
| 服务器目录入库 | 素材库硬链接；白名单 `INGEST_ALLOW_ROOTS` |
| 外部上传 API | 见 [外部API-素材库上传](./外部API-素材库上传.md)（跨机或无硬链时） |

---

## 后续工程（可选）

- [ ] `scripts/annohub_export_yolo_seg.py`：输入 `asset_id`，输出 ingest 下 YOLO-seg 树（硬链 images + 写 labels/data.yaml）
- [ ] 文档中挂「一键：导出 → 打印 LabelTrace 应填路径」
- [ ] 多类别 / detect / obb 几何分支复用同一导出框架

完成导出脚本后，本样例 545 的操作可收成两条命令：导出 + 在 UI 填路径导入。

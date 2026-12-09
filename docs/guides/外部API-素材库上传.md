# 外部 API：创建素材库与上传素材

面向 **AI Agent / 脚本 / 第三方系统** 调用 LabelTrace HTTP API：登录 →（选用）项目 → **创建素材库** → **上传本地图片或视频**。

领域概念见 [概念与关系](./概念与关系.md)。本文只覆盖「入库」最小闭环；加入数据集、标注、发版见 [数据集从上传到发版](./数据集从上传到发版.md)。

---

## 约定

| 项 | 说明 |
|----|------|
| Base URL | 开发常见 `http://127.0.0.1:8000`；经前端反代则为同源 `/api`（下文路径均含 `/api/v1`） |
| 鉴权 | 除特别说明外，请求头：`Authorization: Bearer <access_token>` |
| 权限 | 创建素材库、上传素材：项目角色须为 **owner** 或 **annotator**（viewer 只读） |
| 禁止静默建库 | API **不会**因上传而自动创建素材库；须先 `POST .../libraries` 或使用已有 `library_id` |

开发环境若开启 `AUTH_ALLOW_DEV_HEADER`，测试可用 `X-User-Id: <用户名>` 代替 Bearer（**生产勿用**）。

---

## 流程总览

```text
1. POST /api/v1/auth/login          → access_token
2. GET  /api/v1/projects            → project_id（或已知项目 UUID）
3. POST /api/v1/projects/{project_id}/libraries  → library_id
4. POST /api/v1/libraries/{library_id}/assets    → 上传文件（可循环多次）
5. GET  /api/v1/libraries/{library_id}/assets    → 分页核对（可选）
```

---

## 1. 登录拿 Token

```http
POST /api/v1/auth/login
Content-Type: application/json

{"username":"your_user","password":"your_password"}
```

成功示例：

```json
{
  "access_token": "<jwt>",
  "token_type": "bearer",
  "user": { "id": "<uuid>", "username": "your_user", "is_platform_admin": false }
}
```

后续请求：

```http
Authorization: Bearer <jwt>
```

账号须已审批通过（若开启了注册审核）。401：用户名密码错误或未登录。

---

## 2. 确认项目

调用方须有项目成员身份。列出可见项目：

```http
GET /api/v1/projects
Authorization: Bearer <jwt>
```

响应为项目数组，取 `id` 作为 `project_id`。也可在 UI 地址栏 `/p/<projectId>/...` 中直接拷贝。

如需新建项目（调用方将成为 owner）：

```http
POST /api/v1/projects
Authorization: Bearer <jwt>
Content-Type: application/json

{"name":"外部导入项目"}
```

---

## 3. 创建素材库

```http
POST /api/v1/projects/{project_id}/libraries
Authorization: Bearer <jwt>
Content-Type: application/json

{"name":"AI上传-2026-03-09","parent_id":null}
```

| 字段 | 类型 | 说明 |
|------|------|------|
| `name` | string | 必填；同级（同一 `parent_id`）下不可重名 |
| `parent_id` | uuid \| null | 可选；嵌套子库时填父库 id |

成功 **201**，正文含：

```json
{
  "id": "<library_uuid>",
  "project_id": "<project_uuid>",
  "parent_id": null,
  "name": "AI上传-2026-03-09",
  "path": "AI上传-2026-03-09",
  "video_count": 0,
  "image_count": 0,
  "child_count": 0
}
```

记下 **`id`（library_id）** 供上传使用。

列出已有库（避免重复创建）：

```http
GET /api/v1/projects/{project_id}/libraries?flat=true&limit=60&offset=0
Authorization: Bearer <jwt>
```

`flat=true` 返回分页对象 `{ items, total, limit, offset }`（可加 `q`、`sort=created_at_asc|created_at_desc|name_asc|name_desc|path_asc|path_desc`；可选 `parent_id` 限定该库下的子孙，不含自身）。不带 `flat` 时按 `parent_id` 一层列出数组。

冲突：同级重名 → **409**。

---

## 4. 上传素材到素材库

```http
POST /api/v1/libraries/{library_id}/assets
Authorization: Bearer <jwt>
Content-Type: multipart/form-data
```

表单字段名必须是 **`file`**（单文件）。根据扩展名/MIME 自动走图片或视频入库。

| 类型 | 常见扩展名 |
|------|------------|
| 图片 | `.jpg` `.jpeg` `.png` `.webp` `.bmp` `.gif` |
| 视频 | `.mp4` `.mov` `.avi` `.mkv` `.webm` `.m4v` |

成功 **201**，返回素材对象（节选）：

```json
{
  "id": "<asset_uuid>",
  "project_id": "<project_uuid>",
  "media_kind": "image",
  "library_id": "<library_uuid>",
  "library_visible": true,
  "origin": "upload",
  "filename": "shot001.jpg",
  "width": 1920,
  "height": 1080,
  "content_hash": "...",
  "size_bytes": 123456
}
```

- 空文件 → 校验错误（4xx）。  
- 无写权限 / 非成员 → **403**。  
- 库不存在 → **404**。  
- 视频上传会做 probe/封面，单文件可能较慢；大目录请客户端限流、分批上传。

### curl

```bash
BASE=http://127.0.0.1:8000
TOKEN=...          # 登录得到的 access_token
PROJECT_ID=...
LIBRARY_ID=...

# 创建素材库
curl -sS -X POST "$BASE/api/v1/projects/$PROJECT_ID/libraries" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"AI上传","parent_id":null}'

# 上传一张图
curl -sS -X POST "$BASE/api/v1/libraries/$LIBRARY_ID/assets" \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@/path/to/local/shot001.jpg"

# 上传视频
curl -sS -X POST "$BASE/api/v1/libraries/$LIBRARY_ID/assets" \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@/path/to/local/clip.mp4"
```

### Python（requests）

```python
from pathlib import Path
import requests

BASE = "http://127.0.0.1:8000/api/v1"

def login(username: str, password: str) -> str:
    r = requests.post(
        f"{BASE}/auth/login",
        json={"username": username, "password": password},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["access_token"]

def create_library(token: str, project_id: str, name: str) -> str:
    r = requests.post(
        f"{BASE}/projects/{project_id}/libraries",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": name, "parent_id": None},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()["id"]

def upload_file(token: str, library_id: str, path: Path) -> dict:
    with path.open("rb") as f:
        r = requests.post(
            f"{BASE}/libraries/{library_id}/assets",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": (path.name, f)},
            timeout=600,  # 视频宜加长
        )
    r.raise_for_status()
    return r.json()

def upload_directory(token: str, library_id: str, folder: Path) -> list[dict]:
    exts = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif",
            ".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}
    out = []
    for p in sorted(folder.rglob("*")):
        if p.is_file() and p.suffix.lower() in exts:
            out.append(upload_file(token, library_id, p))
            print("ok", p.name, out[-1]["id"])
    return out

if __name__ == "__main__":
    token = login("your_user", "your_password")
    project_id = "........-....-....-....-............"
    library_id = create_library(token, project_id, "AI上传-批次1")
    upload_directory(token, library_id, Path(r"D:\data\batch1"))
```

给 AI Agent 的提示要点：

1. 先 login，缓存 `access_token`。  
2. 使用调用方提供的 `project_id`，或 `GET /projects` 解析。  
3. **先创建（或查询）素材库**，再对每个本地文件 `POST .../assets`，字段名固定为 `file`。  
4. 单文件失败时记录路径与响应体，继续下一文件（或按业务中止）。  
5. 不要假设存在「默认素材库」；缺库则显式创建。

---

## 5. 核对列表（可选）

```http
GET /api/v1/libraries/{library_id}/assets?limit=60&offset=0&media_kind=image
Authorization: Bearer <jwt>
```

| 参数 | 说明 |
|------|------|
| `limit` | 默认 60，最大 200 |
| `offset` | 分页偏移 |
| `media_kind` | 可选 `image` / `video`；省略则两者都返回 |

响应：`{ "items": [...], "total": N, "limit": 60, "offset": 0 }`。

---

## 常见错误

| HTTP | 含义 | 处理 |
|------|------|------|
| 401 | 未登录 / Token 失效 | 重新 login |
| 403 | 非成员或仅 viewer | 换有写权限的账号，或请 owner 加成员 |
| 404 | 项目/库不存在 | 检查 UUID |
| 409 | 同级素材库重名 | 改名或复用已有库 |
| 422 / 业务校验 | 空文件、非法格式等 | 看响应 `detail` |

错误体多为 JSON，`detail` 为可读说明（字符串或结构化字段，视接口而定）。

---

## 范围说明（当前文档）

**已覆盖：** 登录、项目定位、创建/列出素材库、multipart 上传图片/视频、分页列表。

**未覆盖（后续可另开文档）：** 服务器目录硬链接入库（ingest）、抽帧、加入数据集、标注读写、发版导出、平台管理员接口。上传进库后，素材即可在产品 UI 的对应素材库中浏览；进入标注台还需再加入数据集等工作流步骤。

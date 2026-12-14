# Assist 外部 Runner（通用）

把 **独立 venv / GPU 机** 上的推理库（如 WeVisOne-VL）接到 LabelTrace，而不把其依赖装进 LabelTrace 主进程。

## 架构

```text
LabelTrace API  ──HTTP JSON──►  assist_ext/server.py（用外部 python 启动）
                                      │
                                      ▼
                               adapters/<name>.py
                               （如 wevisone_vl）
```

- 契约与 LabelTrace 远程模型一致：`docs/guides/Assist-HTTP-JSON接口.md`（`POST /v1/detect`）。
- **python 解释器路径、模型目录、adapter、device、listen_port** 在超管「模型管理 → **外部 Runner**」配置，**禁止写死在代码里**。
- **不要填 base_url**：外部 Runner 固定本机 `http://127.0.0.1:{listen_port}`。任意远程/他机 HTTP 服务走「远程 HTTP」。
- 启动命令由配置拼出，在本机执行（可 systemd / screen）。

## 启动示例（WeVisOne）

在已安装 `wevisone_vl` 的环境中（同事机常用独立 venv）：

```bash
/data/wevisone/venv/bin/python \
  /path/to/labeltrace/tools/assist_ext/server.py \
  --adapter wevisone_vl \
  --model /data/wevisone/models/WeVisOne-VL-4B \
  --device cuda:0 \
  --dtype bfloat16 \
  --host 0.0.0.0 \
  --port 9101
```

LabelTrace 远程模型 `provider_options` 示例：

```json
{
  "driver": "http_json",
  "python_bin": "/data/wevisone/venv/bin/python",
  "model_path": "/data/wevisone/models/WeVisOne-VL-4B",
  "adapter": "wevisone_vl",
  "device": "cuda:0",
  "dtype": "bfloat16",
  "listen_port": 9101,
  "timeout_s": 120
}
```

保存后系统会写入 `base_url=http://127.0.0.1:9101`。`python_bin` 等用于推荐启动命令；**运行时调本机回环**。

## 新增一种外部引擎

1. 在 `adapters/` 增加模块，实现 `create(model_path, device, dtype, **kw)` → 对象，以及 `detect(image_bgr, *, conf, iou, prompt) -> list[dict]`（dict 与 HTTP JSON `items[]` 元素同形）。
2. 在 `adapters/__init__.py` 注册名称。
3. 超管「外部 Runner」的 **推理引擎** 下拉增加该项（界面不暴露 adapter 这个词）；用户填 Python 路径与模型路径即可。

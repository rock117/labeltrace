# 本地一键：同步到服务器 + Docker(PG/Web) + 宿主机 API（复用 AnnoHub conda dl）
# 用法（仓库根目录）：
#   powershell -File scripts/deploy-host-api.ps1
#
# 等同于：powershell -File scripts/deploy-server.ps1 -HostApi
# 配置见仓库根 .env.server（可参考 .env.server.example）

$ErrorActionPreference = "Stop"
& (Join-Path $PSScriptRoot "deploy-server.ps1") -HostApi @args

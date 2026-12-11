# 只起 Postgres（api/web 在宿主机跑）
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Test-DockerEngine {
    # Windows PowerShell 5.1 会把原生命令的 stderr 变成 ErrorRecord，此处临时放宽以读取退出码
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        docker info *> $null
        return ($LASTEXITCODE -eq 0)
    } finally {
        $ErrorActionPreference = $prev
    }
}

if (-not (Test-DockerEngine)) {
    Write-Host "Docker 引擎不可用（Docker Desktop 没启动，或引擎返回 500）。" -ForegroundColor Yellow
    Write-Host "请先完全退出并重启 Docker Desktop；仍不行则 wsl --shutdown 后再启动。" -ForegroundColor Yellow
    Write-Host "确认 docker info 正常后重跑本脚本。" -ForegroundColor Yellow
    exit 1
}

# 端口优先取 backend/.env 的 DATABASE_URL；没有 .env 或未写端口时用默认 15432
$pgPort = 15432
$envFile = Join-Path (Get-Location) "backend\.env"
if (Test-Path $envFile) {
  $match = Select-String -Path $envFile -Pattern '^\s*DATABASE_URL\s*=\s*\S*@[^:/\s]+:(\d+)/' |
    Select-Object -First 1
  if ($match) {
    $pgPort = [int]$match.Matches[0].Groups[1].Value
  }
}
$env:PG_HOST_PORT = "$pgPort"

Write-Host "Stopping api/web containers (if any)..."
# 容器可能不存在，失败不阻断后续启动
docker compose stop api web 2>&1 | Out-Null

Write-Host "Starting postgres on 127.0.0.1:$pgPort (from backend/.env if present)..."
docker compose up -d postgres
if ($LASTEXITCODE -ne 0) {
  throw "docker compose up -d postgres failed (exit $LASTEXITCODE)"
}

Write-Host ""
Write-Host "Postgres ready: 127.0.0.1:$pgPort  (postgres/postgres/labeltrace)"
Write-Host "Then in two terminals:"
Write-Host "  powershell -File scripts/dev-api.ps1"
Write-Host "  powershell -File scripts/dev-web.ps1"
Write-Host "UI: http://127.0.0.1:5173"

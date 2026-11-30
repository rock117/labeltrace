# Sync repo to remote (from .env.server) and docker compose up --build.
# Usage (repo root):
#   powershell -File scripts/deploy-server.ps1
#   powershell -File scripts/deploy-server.ps1 -SyncOnly
#   powershell -File scripts/deploy-server.ps1 -TransferImages   # 缺镜像时从本机 docker save/load
#   powershell -File scripts/deploy-server.ps1 -ImagesOnly       # 只传镜像，不同步代码
# Requires: OpenSSH ssh/scp, sshpass (password auth), tar；传镜像时还要本机 docker。
# 默认不传镜像。

[CmdletBinding()]
param(
    [switch]$SyncOnly,
    [switch]$TransferImages,
    [switch]$ImagesOnly,
    [string]$EnvFile = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
if (-not $EnvFile) {
    $EnvFile = Join-Path $RepoRoot ".env.server"
}

function Read-DotEnv([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Missing $Path — copy SSH_HOST / SSH_USER / SSH_PASSWORD / REMOTE_DIR there."
    }
    $map = @{}
    Get-Content -LiteralPath $Path -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#")) { return }
        $i = $line.IndexOf("=")
        if ($i -lt 1) { return }
        $k = $line.Substring(0, $i).Trim()
        $v = $line.Substring($i + 1).Trim()
        if (
            ($v.StartsWith('"') -and $v.EndsWith('"')) -or
            ($v.StartsWith("'") -and $v.EndsWith("'"))
        ) {
            $v = $v.Substring(1, $v.Length - 2)
        }
        $map[$k] = $v
    }
    return $map
}

function Require-Cmd([string]$Name) {
    $c = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $c) { throw "Need '$Name' on PATH." }
    return $c.Source
}

$envMap = Read-DotEnv $EnvFile
foreach ($key in @("SSH_HOST", "SSH_USER", "REMOTE_DIR")) {
    if (-not $envMap[$key]) { throw "$EnvFile missing $key" }
}
$hostName = $envMap["SSH_HOST"]
$user = $envMap["SSH_USER"]
$remoteDir = $envMap["REMOTE_DIR"].TrimEnd("/", "\")
$port = if ($envMap["SSH_PORT"]) { $envMap["SSH_PORT"] } else { "22" }
$password = $envMap["SSH_PASSWORD"]

$null = Require-Cmd "ssh"
$null = Require-Cmd "scp"
$null = Require-Cmd "tar"
if ($password) {
    $null = Require-Cmd "sshpass"
    $env:SSHPASS = $password
}

$sshTarget = "${user}@${hostName}"
$sshOpts = @(
    "-p", $port,
    "-o", "StrictHostKeyChecking=accept-new",
    "-o", "ServerAliveInterval=30"
)
$scpOpts = @(
    "-P", $port,
    "-o", "StrictHostKeyChecking=accept-new"
)

function Invoke-Remote([string]$RemoteBash) {
    if ($password) {
        & sshpass -e ssh @sshOpts $sshTarget $RemoteBash
    } else {
        & ssh @sshOpts $sshTarget $RemoteBash
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Remote command failed (exit $LASTEXITCODE)"
    }
}

function Invoke-RemoteCapture([string]$RemoteBash) {
    if ($password) {
        $out = & sshpass -e ssh @sshOpts $sshTarget $RemoteBash 2>&1
    } else {
        $out = & ssh @sshOpts $sshTarget $RemoteBash 2>&1
    }
    return ($out | Out-String).Trim()
}

function Send-File([string]$Local, [string]$RemotePath) {
    if ($password) {
        & sshpass -e scp @scpOpts $Local "${sshTarget}:${RemotePath}"
    } else {
        & scp @scpOpts $Local "${sshTarget}:${RemotePath}"
    }
    if ($LASTEXITCODE -ne 0) {
        throw "scp failed (exit $LASTEXITCODE)"
    }
}

function Test-LocalDockerImage([string]$Name) {
    docker image inspect $Name 1>$null 2>$null
    return ($LASTEXITCODE -eq 0)
}

function Test-RemoteDockerImage([string]$Name) {
    $r = Invoke-RemoteCapture "docker image inspect '$Name' >/dev/null 2>&1 && echo YES || echo NO"
    return ($r -match "YES")
}

# 服务器离线时从本机补齐；web 用 node:22-alpine，不再传 nginx
$RequiredImages = @(
    "postgres:16-alpine",
    "python:3.12-slim",
    "node:22-alpine"
)

function Transfer-MissingImages {
    $null = Require-Cmd "docker"
    Write-Host "Checking base images on server (missing -> transfer from local docker)..."
    foreach ($img in $RequiredImages) {
        if (Test-RemoteDockerImage $img) {
            Write-Host "[remote] $img"
            continue
        }
        Write-Host "[need  ] $img on server"
        $localName = $img
        if (-not (Test-LocalDockerImage $localName)) {
            throw "Local docker missing $img — pull it on this machine first, then re-run."
        }
        $safe = ($img -replace "[:/]", "_")
        $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $tarPath = Join-Path $env:TEMP "labeltrace-img-$safe-$stamp.tar"
        $remoteTar = "/tmp/labeltrace-img-$safe-$stamp.tar"
        try {
            Write-Host "[save  ] $localName -> $tarPath"
            docker save -o $tarPath $localName
            if ($LASTEXITCODE -ne 0) { throw "docker save failed for $localName" }
            Write-Host "[upload] $tarPath"
            Send-File $tarPath $remoteTar
            Write-Host "[load  ] on server"
            Invoke-Remote "set -euo pipefail; docker load -i '$remoteTar'; rm -f '$remoteTar'; docker image inspect '$img' >/dev/null"
            Write-Host "[ok    ] $img"
        } finally {
            Remove-Item -LiteralPath $tarPath -Force -ErrorAction SilentlyContinue
        }
    }
}

Write-Host "Deploy target: ${sshTarget}:${remoteDir} (port $port)"

try {
    if ($ImagesOnly -or $TransferImages) {
        Transfer-MissingImages
        if ($ImagesOnly) {
            Write-Host "ImagesOnly: done."
            return
        }
    }

    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $archive = Join-Path $env:TEMP "labeltrace-deploy-$stamp.tgz"
    $remoteArchive = "/tmp/labeltrace-deploy-$stamp.tgz"

    $excludes = @(
        "--exclude=.git",
        "--exclude=.env.server",
        "--exclude=backend/.env",
        "--exclude=backend/.venv",
        "--exclude=backend/data",
        "--exclude=frontend/node_modules",
        "--exclude=frontend/dist",
        "--exclude=frontend/.vite",
        "--exclude=__pycache__",
        "--exclude=.pytest_cache",
        "--exclude=.mypy_cache",
        "--exclude=.ruff_cache",
        "--exclude=.cursor",
        "--exclude=agent-transcripts",
        "--exclude=*.pyc",
        "--exclude=.DS_Store"
    )

    Write-Host "Packing $RepoRoot -> $archive"
    Push-Location $RepoRoot
    try {
        & tar -czf $archive @excludes .
        if ($LASTEXITCODE -ne 0) { throw "tar failed (exit $LASTEXITCODE)" }
    } finally {
        Pop-Location
    }

    try {
        Write-Host "Upload $archive"
        Send-File $archive $remoteArchive

        $remoteDirQ = $remoteDir.Replace("'", "'\''")
        $extract = @"
set -euo pipefail
mkdir -p '$remoteDirQ'
tar -xzf '$remoteArchive' -C '$remoteDirQ'
rm -f '$remoteArchive'
mkdir -p '$remoteDirQ/backend/data/blobs' '$remoteDirQ/backend/data/ingest'
"@
        Write-Host "Extract on server"
        Invoke-Remote $extract

        if ($SyncOnly) {
            Write-Host "SyncOnly: skip docker compose."
            return
        }

        $up = @"
set -euo pipefail
cd '$remoteDirQ'
if ! command -v docker >/dev/null 2>&1; then
  echo 'docker not found on server' >&2
  exit 1
fi
# 宿主机 HTTP_PROXY=127.0.0.1 进不了构建容器；部署时清掉
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy || true
export http_proxy= https_proxy= HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= all_proxy=
export LOCAL_ONLY=1
export NODE_IMAGE=node:22-alpine
if [ -f scripts/ensure-base-images.sh ]; then
  bash scripts/ensure-base-images.sh
fi
docker compose -f docker-compose.yml -f docker-compose.server.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.server.yml ps
echo
echo "Web:  http://$($hostName):38471"
echo "API:  http://$($hostName):8001/docs"
"@
        Write-Host "docker compose (server/local-only) up -d --build"
        Invoke-Remote $up
        Write-Host "Done."
    } finally {
        Remove-Item -LiteralPath $archive -Force -ErrorAction SilentlyContinue
    }
} finally {
    Remove-Item Env:SSHPASS -ErrorAction SilentlyContinue
}

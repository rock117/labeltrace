# Prefer local base images; if missing, pull via China mirrors and retag to short names.
# Usage: powershell -File scripts/ensure-base-images.ps1
# Optional: $env:DOCKER_MIRRORS = "m.daocloud.io/docker.io/library,dockerproxy.net/library"
# Optional: $env:LOCAL_ONLY = "1"  (never pull; fail if required missing)
# Optional: $env:NODE_IMAGE = "node:22-alpine"

$ErrorActionPreference = "Continue"
$LocalOnly = ($env:LOCAL_ONLY -eq "1")
$NodeImage = if ($env:NODE_IMAGE) { $env:NODE_IMAGE } else { "node:22-bookworm-slim" }

# Prefer DaoCloud m.daocloud.io/docker.io/... (more reliable than docker.m.daocloud.io alias)
$DefaultMirrors = @(
    "m.daocloud.io/docker.io/library",
    "docker.m.daocloud.io/library",
    "dockerproxy.net/library",
    "docker.1ms.run/library",
    "hub.rat.dev/library",
    "docker.xuanyuan.me/library"
)
if ($env:DOCKER_MIRRORS) {
    $Mirrors = @($env:DOCKER_MIRRORS.Split(",") | ForEach-Object { $_.Trim().TrimEnd("/") } | Where-Object { $_ })
} elseif ($env:DOCKER_MIRROR) {
    $Mirrors = @($env:DOCKER_MIRROR.TrimEnd("/"))
} else {
    $Mirrors = $DefaultMirrors
}

# nginx 已改为 Node 静态服务，不再要求 nginx 镜像
$Images = @(
    "python:3.12-slim",
    "postgres:16-alpine",
    $NodeImage
)

function Test-LocalImage([string]$Name) {
    docker image inspect $Name 1>$null 2>$null
    return ($LASTEXITCODE -eq 0)
}

Write-Host "Docker mirrors: $($Mirrors -join ', ')  LOCAL_ONLY=$LocalOnly  NODE_IMAGE=$NodeImage"
$missing = $false
foreach ($img in $Images) {
    if (Test-LocalImage $img) {
        Write-Host "[local] $img"
        continue
    }
    if ($img -eq "node:22-bookworm-slim" -and (Test-LocalImage "node:22-alpine")) {
        Write-Host "[local] node:22-alpine (set NODE_IMAGE=node:22-alpine for web build)"
        continue
    }

    if ($LocalOnly) {
        Write-Host "[missing] $img (LOCAL_ONLY=1, will not pull)"
        $missing = $true
        continue
    }

    $ok = $false
    foreach ($mirror in $Mirrors) {
        $remote = "$mirror/$img"
        Write-Host "[pull ] $remote -> $img"
        & docker pull $remote
        if ($LASTEXITCODE -ne 0) { continue }

        & docker tag $remote $img
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[error] tag failed: $remote -> $img"
            continue
        }
        Write-Host "[tag  ] $remote -> $img"
        $ok = $true
        break
    }

    if (-not $ok) {
        Write-Host "[retry] docker.io/$img"
        & docker pull $img
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to pull $img (all mirrors and docker.io)"
        }
    }
}

if ($missing) {
    throw "Required base images missing. Need python:3.12-slim, postgres:16-alpine, and Node 22 ($NodeImage or node:22-alpine)."
}

Write-Host "Base images ready."

[CmdletBinding()]
param(
    [ValidatePattern('^[a-z0-9][a-z0-9_-]+$')][string]$ProjectName = 'retrorank',
    [ValidateRange(1024,65535)][int]$FrontendPort = 5173,
    [string]$ArtifactInbox = '',
    [switch]$Build
)

$ErrorActionPreference = 'Stop'
Push-Location (Split-Path -Parent $PSScriptRoot)
$savedInbox = $env:ARTIFACT_INBOX
try {
    docker version --format '{{.Server.Version}}' | Out-Null
    if ($LASTEXITCODE) { throw 'Khởi động Docker Desktop ở chế độ Linux containers rồi thử lại.' }
    pwsh -NoProfile -File scripts/setup.ps1 -FrontendPort $FrontendPort
    if ($LASTEXITCODE) { throw 'Không tạo được cấu hình .env.' }
    $compose = @('compose', '-p', $ProjectName)
    if ($ArtifactInbox) {
        $env:ARTIFACT_INBOX = (Resolve-Path -LiteralPath $ArtifactInbox).Path
        foreach ($name in @('code.zip','predictions_and_statistics.zip','ranker_features.zip','selected_models.zip')) {
            if (-not (Test-Path -LiteralPath (Join-Path $env:ARTIFACT_INBOX $name) -PathType Leaf)) {
                throw "Thiếu $name trong thư mục artifact. Xem hướng dẫn khởi chạy trong README.md."
            }
        }
    }
    $raw = docker @compose config --format json
    if ($LASTEXITCODE) { throw 'Cấu hình Docker Compose không hợp lệ.' }
    $config = ($raw -join "`n") | ConvertFrom-Json
    $port = [int]$config.services.frontend.ports[0].published
    $current = docker @compose port frontend 8080 2>$null
    if (-not $current -and (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)) {
        throw "Cổng $port đang được dùng. Điều chỉnh FRONTEND_PORT và APP_ORIGIN trong .env cùng nhau."
    }
    $up = @('up', '-d', '--wait')
    if ($Build) { $up += '--build' }
    docker @compose @up
    if ($LASTEXITCODE) { throw 'Stack chưa ready. Xem docker compose ps và logs.' }
    if ($ArtifactInbox) {
        docker @compose --profile research run --rm importer python -m app.benchmark.cli import --version 0.1.0
        if ($LASTEXITCODE) { throw 'Không xác minh hoặc nhập được benchmark.' }
        & ./scripts/setup-checkpoint.ps1 -Inbox $env:ARTIFACT_INBOX -ProjectName $ProjectName
    }
    Write-Output "RetroRank local: http://localhost:$port"
} finally {
    $env:ARTIFACT_INBOX = $savedInbox
    Pop-Location
}

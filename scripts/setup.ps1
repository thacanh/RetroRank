[CmdletBinding()]
param(
    [ValidateRange(1024,65535)]
    [int] $FrontendPort = 5173,
    [string] $AppOrigin = ""
)

$ErrorActionPreference = "Stop"
$envPath = Join-Path (Split-Path -Parent $PSScriptRoot) ".env"
if (Test-Path -LiteralPath $envPath) {
    Write-Output ".env already exists."
    exit 0
}
if (-not $AppOrigin) { $AppOrigin = "http://localhost:$FrontendPort" }
$originUri = [uri]$AppOrigin
if ($originUri.Scheme -notin @("http", "https") -or $originUri.GetLeftPart([System.UriPartial]::Authority) -cne $AppOrigin -or $originUri.UserInfo) {
    throw "AppOrigin must be a complete HTTP(S) origin."
}
function New-Secret {
    [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)).ToLowerInvariant()
}
$secure = ($originUri.Scheme -eq "https").ToString().ToLowerInvariant()
$signup = ($originUri.Scheme -eq "http").ToString().ToLowerInvariant()
@(
    "MYSQL_ROOT_PASSWORD=$(New-Secret)"
    "MYSQL_MIGRATION_PASSWORD=$(New-Secret)"
    "DB_PASSWORD=$(New-Secret)"
    "SESSION_HMAC_KEY=$(New-Secret)"
    "APP_ORIGIN=$AppOrigin"
    "FRONTEND_PORT=$FrontendPort"
    "COOKIE_SECURE=$secure"
    "TRUST_PROXY=true"
    "SIGNUP_ENABLED=$signup"
) | Set-Content -LiteralPath $envPath -Encoding utf8NoBOM
Write-Output "Created .env with generated local credentials."

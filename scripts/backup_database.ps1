[CmdletBinding()]
param(
    [ValidatePattern('^[a-z0-9][a-z0-9_-]+$')][string]$ProjectName = 'retrorank',
    [string]$Destination = './backups'
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'mysql-stream.ps1')
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $directory = (New-Item -ItemType Directory -Force $Destination).FullName
    $name = "$ProjectName-$([DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffffZ')).dump.sql"
    $file = Join-Path $directory $name
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $query = 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysqldump -u root --single-transaction --quick --skip-lock-tables --set-gtid-purged=OFF --no-tablespaces --no-create-db "$MYSQL_DATABASE"'
    Invoke-MySqlStream -ProjectName $ProjectName -Command $query -File "$file.partial"
    $digest = (Get-FileHash -LiteralPath "$file.partial" -Algorithm SHA256).Hash.ToLowerInvariant()
    [IO.File]::Move("$file.partial", $file)
    "$digest  $name" | Set-Content -LiteralPath "$file.sha256" -Encoding utf8NoBOM
    [pscustomobject]@{ path = $file; bytes = (Get-Item -LiteralPath $file).Length; sha256 = $digest; seconds = $timer.Elapsed.TotalSeconds }
} finally { Pop-Location }

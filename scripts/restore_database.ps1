[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-z0-9][a-z0-9_-]+$')][string]$ProjectName,
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9_]+$')][string]$Database,
    [Parameter(Mandatory)][string]$ConfirmTarget,
    [Parameter(Mandatory)][string]$BackupPath
)

$ErrorActionPreference = 'Stop'
if ($ProjectName -eq 'retrorank' -or $ConfirmTarget -cne "${ProjectName}:$Database") {
    throw 'Specify the exact project:database confirmation for a separate recovery project.'
}
$file = (Resolve-Path -LiteralPath $BackupPath).Path
$expected = ([IO.File]::ReadAllText("$file.sha256") -split '\s+')[0]
if ($expected -notmatch '^[0-9a-f]{64}$' -or $expected -ne (Get-FileHash -LiteralPath $file).Hash) {
    throw 'Backup SHA-256 verification failed.'
}
. (Join-Path $PSScriptRoot 'mysql-stream.ps1')
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $running = docker compose -p $ProjectName ps --services --status running
    if ($LASTEXITCODE -or @($running).Count -ne 1 -or $running -ne 'mysql') {
        throw 'Restore requires an isolated project with only MySQL running.'
    }
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $command = 'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; test "$MYSQL_DATABASE" = "{0}"; existing=$(mysql -u root -N -D "$MYSQL_DATABASE" -e "SHOW TABLES" </dev/null); test -z "$existing"; exec mysql -u root -D "$MYSQL_DATABASE"' -f $Database
    Invoke-MySqlStream -ProjectName $ProjectName -Command $command -File $file -Restore
    [pscustomobject]@{ project = $ProjectName; database = $Database; sha256 = $expected; seconds = $timer.Elapsed.TotalSeconds }
} finally { Pop-Location }

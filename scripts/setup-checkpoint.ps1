[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Inbox,
    [switch]$TestDatabase,
    [ValidatePattern('^[a-z0-9][a-z0-9_-]+$')][string]$ProjectName = 'retrorank',
    [string]$EvidencePath = ''
)
$ErrorActionPreference = "Stop"
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $inputDirectory = (Resolve-Path -LiteralPath $Inbox).Path
    $checkpointDirectory = (New-Item -ItemType Directory -Force artifacts/checkpoint).FullName
    if (-not $EvidencePath) { $EvidencePath = Join-Path (Get-Location).Path 'artifacts/checkpoint/validation.json' }
    $evidenceFile = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($EvidencePath)
    $evidenceDirectory = (New-Item -ItemType Directory -Force (Split-Path -Parent $evidenceFile)).FullName
    $composeArgs = @("compose", "-p", $ProjectName)
    if ($TestDatabase) {
        if ($PSBoundParameters.ContainsKey('ProjectName')) { throw 'Specify TestDatabase or ProjectName.' }
        $ProjectName = 'retrorank-m1-test'
        $composeArgs = @("compose", "-p", $ProjectName, "-f", "compose.yaml", "-f", "compose.test.yaml")
    }
    docker @composeArgs build worker
    if ($LASTEXITCODE) { throw "Worker build failed." }
    $image = "$ProjectName-worker"
    $verifyArgs = @(
        "run", "--rm", "--network", "none", "--cpus", "2", "--memory", "3g",
        "--mount", "type=bind,source=$inputDirectory,target=/inbox,readonly",
        "--mount", "type=bind,source=$checkpointDirectory,target=/out",
        "--mount", "type=bind,source=$evidenceDirectory,target=/reports",
        $image, "python", "-m", "app.ml.verify", "--inbox", "/inbox",
        "--store", "/out", "--evidence", "/reports/$(Split-Path -Leaf $evidenceFile)"
    )
    docker @verifyArgs
    if ($LASTEXITCODE) { throw "Checkpoint parity did not pass. See the validation evidence." }
    docker @composeArgs up --wait -d mysql backend worker
    if ($LASTEXITCODE) { throw "Compose dependencies did not become healthy." }
    docker @composeArgs exec -T worker python -m app.jobs.registry /checkpoints/historical-primary-42
    if ($LASTEXITCODE) { throw "Model registry did not accept the bundle." }
} finally {
    Pop-Location
}

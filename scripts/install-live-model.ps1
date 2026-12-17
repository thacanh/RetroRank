[CmdletBinding()]
param([Parameter(Mandatory)][string] $SourceDirectory)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$source = (Resolve-Path -LiteralPath $SourceDirectory).Path
$destination = Join-Path $repo 'artifacts/live-model'
$assets = @{
    'uspto_model.onnx' = 'bd0a3cb74cd7068de474c8fb789a00a66bc42c75636d66510ccac585ebe928f8'
    'uspto_templates.csv.gz' = 'a4f1945e90cfa195538320833d68aed38f14e2fcc2f8afb5d958bc920edcafbe'
}
foreach ($name in $assets.Keys) {
    if ((Get-FileHash -LiteralPath (Join-Path $source $name)).Hash -ne $assets[$name]) {
        throw "Unexpected checksum for $name."
    }
}
New-Item -Path $destination -ItemType Directory -Force | Out-Null
foreach ($name in $assets.Keys) {
    $target = Join-Path $destination $name
    if (Test-Path -LiteralPath $target) {
        if ((Get-FileHash -LiteralPath $target).Hash -ne $assets[$name]) {
            throw "A different asset already exists at $target."
        }
    } else {
        Copy-Item -LiteralPath (Join-Path $source $name) -Destination $target
        if ((Get-FileHash -LiteralPath $target).Hash -ne $assets[$name]) {
            throw "Copy verification failed for $name."
        }
    }
}

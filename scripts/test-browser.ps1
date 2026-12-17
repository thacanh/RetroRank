[CmdletBinding()]
param([switch]$Final)
$ErrorActionPreference = "Stop"
Push-Location (Split-Path -Parent $PSScriptRoot)

try {
    $testCompose = @("compose", "-p", "retrorank-m1-test", "-f", "compose.yaml", "-f", "compose.test.yaml", "--profile", "testing")
    $services = @("mysql", "backend", "frontend")
    docker @testCompose up --build -d --wait @services
    if ($LASTEXITCODE -ne 0) { throw "Test stack did not become ready." }
    docker @testCompose build backend-tests
    if ($LASTEXITCODE -ne 0) { throw "Test image build failed." }

    $env:RR_E2E_ADMIN_EMAIL = "e2e-admin-$([Guid]::NewGuid().ToString('N'))@example.com"
    $env:RR_E2E_ADMIN_PASSWORD = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(24))
    $env:RR_E2E_USER_EMAIL = "e2e-rank-$([Guid]::NewGuid().ToString('N'))@example.com"
    $env:RR_E2E_USER_PASSWORD = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(24))
    $fixtureEnv = @("-e", "RR_E2E_ADMIN_EMAIL", "-e", "RR_E2E_ADMIN_PASSWORD", "-e", "RR_E2E_USER_EMAIL", "-e", "RR_E2E_USER_PASSWORD")
    docker @testCompose run --rm --no-deps @fixtureEnv backend-tests python -m tests.bootstrap_e2e
    if ($LASTEXITCODE -ne 0) { throw "Failed to initialize the isolated test administrator." }

    $screens = @()
    if ($Final) {
        $screens = @('-e', 'RR_SCREENSHOTS_DIR=/final-screenshots/accounts', '-e', 'RR_E2E_REPORT=/release-evidence/playwright.json')
    }
    docker @testCompose run --rm --no-deps @fixtureEnv @screens browser-tests sh -ec 'npm ci --no-audit && npm run test:e2e -- accounts.spec.ts release.spec.ts'
    if ($LASTEXITCODE -ne 0) { throw "Playwright suite failed." }
} finally {
    Remove-Item Env:RR_E2E_ADMIN_EMAIL,Env:RR_E2E_ADMIN_PASSWORD,Env:RR_E2E_USER_EMAIL,Env:RR_E2E_USER_PASSWORD -ErrorAction SilentlyContinue
    Pop-Location
}

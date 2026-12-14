[CmdletBinding()]
param([switch]$Benchmark, [switch]$Checkpoint)
$ErrorActionPreference = "Stop"
Push-Location (Split-Path -Parent $PSScriptRoot)
$testCompose = @("compose", "-p", "retrorank-m1-test", "-f", "compose.yaml", "-f", "compose.test.yaml")
$databaseStopped = $false

try {
    $createAccount = @'
import json
import sys
from ipaddress import IPv6Address
from uuid import uuid4
from urllib.request import Request, urlopen
from app.config import settings

assert settings().db_name == "retrorank_m1_test" and settings().trust_proxy
base = "http://127.0.0.1:8000/api/v1"
address, password = f"persist-{uuid4().hex}@example.com", uuid4().hex
test_ip = str(IPv6Address((0x20010DB8 << 96) | (uuid4().int & ((1 << 96) - 1))))
def post(route, payload):
    return urlopen(Request(base + route, json.dumps(payload).encode(), {
        "Origin": settings().app_origin, "Content-Type": "application/json", "X-Real-IP": test_ip,
    }), timeout=8)
with post("/auth/register", {"email": address, "display_name": "Kiểm thử persistence", "password": password}) as reply:
    assert reply.status == 201
    user_id = json.load(reply)["id"]
with post("/auth/login", {"email": address, "password": password}) as reply:
    cookie = next(line.split(";")[0] for line in reply.headers.get_all("Set-Cookie") if line.startswith("rr_session="))
saved = {"email": address, "password": password, "cookie": cookie, "id": user_id, "test_ip": test_ip}
if sys.argv[1] == "benchmark":
    with urlopen(Request(base + "/benchmark/overview", headers={"Cookie": cookie}), timeout=8) as reply:
        saved["release"] = json.load(reply)["release"]
print(json.dumps(saved))
'@
    $scope = if ($Benchmark) { 'benchmark' } else { 'auth' }
    $state = docker @testCompose exec -T backend python -c $createAccount $scope
    if ($LASTEXITCODE -ne 0 -or -not $state) { throw "Could not seed the isolated persistence test." }

    if ($Checkpoint) {
        $snapshotRankings = @'
import hashlib
import json
from sqlalchemy import select
from app.config import settings
from app.db import engine
from app.jobs.tables import rankings

assert settings().db_name == "retrorank_m1_test"
with engine().connect() as db:
    rows = [tuple(row) for row in db.execute(select(rankings).order_by(rankings.c.run_id, rankings.c.prior_rank))]
assert rows, "Run the checkpoint browser suite before testing persistence"
print(f"{len(rows)} rows, SHA-256 {hashlib.sha256(json.dumps(rows).encode()).hexdigest()}")
'@
        $rankingBefore = docker @testCompose exec -T backend python -c $snapshotRankings
        if ($LASTEXITCODE -ne 0 -or -not $rankingBefore) { throw "Could not snapshot test rankings." }
    }

    docker @testCompose restart backend frontend
    if ($LASTEXITCODE -ne 0) { throw "Application restart failed." }
    docker @testCompose stop mysql
    if ($LASTEXITCODE -ne 0) { throw "Stopping test MySQL failed." }
    $databaseStopped = $true

    $checkOutage = @'
from urllib.error import HTTPError
from urllib.request import urlopen
base = "http://127.0.0.1:8000/api/v1/health"
with urlopen(base + "/live", timeout=8) as response:
    assert response.status == 200
try:
    urlopen(base + "/ready", timeout=8)
except HTTPError as error:
    assert error.code == 503
    print("Outage: liveness 200, readiness 503")
else:
    raise AssertionError("Readiness incorrectly succeeded while MySQL was stopped")
'@
    docker @testCompose exec -T backend python -c $checkOutage
    if ($LASTEXITCODE -ne 0) { throw "Readiness check failed during outage." }

    docker @testCompose up -d --wait mysql
    if ($LASTEXITCODE -ne 0) { throw "MySQL restart failed." }
    $databaseStopped = $false

    $verifyAccount = @'
import json
import sys
from urllib.request import Request, urlopen
from app.config import settings
from app.db import SCHEMA_REVISION, database_status
base = "http://127.0.0.1:8000/api/v1"
saved = json.load(sys.stdin)
with urlopen(Request(base + "/auth/me", headers={"Cookie": saved["cookie"]}), timeout=8) as response:
    assert json.load(response)["id"] == saved["id"]
payload = json.dumps({key: saved[key] for key in ("email", "password")}).encode()
with urlopen(Request(base + "/auth/login", payload, {
    "Origin": settings().app_origin, "Content-Type": "application/json", "X-Real-IP": saved["test_ip"],
}), timeout=8) as response:
    assert json.load(response)["user"]["id"] == saved["id"]
version, revision = database_status()
assert revision == SCHEMA_REVISION
print(f"Persistence: existing session, fresh login and {revision} verified on MySQL {version}")
if "release" in saved:
    with urlopen(Request(base + "/benchmark/overview", headers={"Cookie": saved["cookie"]}), timeout=8) as response:
        assert json.load(response)["release"] == saved["release"]
    print("Persistence: published benchmark version and counts unchanged")
'@
    $state | docker @testCompose exec -T backend python -c $verifyAccount
    if ($LASTEXITCODE -ne 0) { throw "Persistence verification failed." }
    if ($Checkpoint) {
        docker @testCompose restart worker
        if ($LASTEXITCODE -ne 0) { throw "Checkpoint worker restart failed." }
        $rankingAfter = docker @testCompose exec -T backend python -c $snapshotRankings
        if ($LASTEXITCODE -ne 0 -or $rankingAfter -ne $rankingBefore) { throw "Checkpoint rankings changed after restart." }
        Write-Output "Persistence: checkpoint rankings unchanged ($rankingAfter)"
    }
} finally {
    if ($databaseStopped) { docker @testCompose up -d --wait mysql }
    Pop-Location
}

import json
import subprocess
from time import perf_counter

COMPOSE = [
    "docker", "compose", "-p", "retrorank-m1-test", "-f", "compose.yaml", "-f", "compose.test.yaml",
    "--profile", "testing",
]

FIXTURE = """
import json
import sys
from time import monotonic, sleep
from sqlalchemy import func, select
from app.config import settings
from app.db import engine
from app.jobs import tables as t
from app.models import User
from tests.test_mysql_api import make_client, register, login
from tests.test_checkpoint_queue import enqueue, payload

assert settings().allow_test_db and settings().db_name == "retrorank_m1_test"
with make_client() as client:
    address, owner = register(client)
    assert login(client, address).status_code == 200
    configuration = payload(client)
    print("READY", flush=True)
    assert sys.stdin.readline().strip() == "submit"
    job = enqueue(client, configuration)
    url = "/api/v1/jobs/" + job["id"]
    with engine().begin() as connection:
        connection.scalar(select(User.id).where(User.id == int(owner)).with_for_update())
        print("QUEUED", flush=True)
        deadline = monotonic() + 20
        while monotonic() < deadline:
            row = connection.execute(select(t.jobs).where(t.jobs.c.id == job["id"])).mappings().one()
            if row["status"] == "RUNNING":
                break
            sleep(0.05)
        assert row["status"] == "RUNNING" and row["attempts"] == 1
        print("CLAIMED", row["worker_id"], flush=True)
        assert sys.stdin.readline().strip() == "released"
    deadline = monotonic() + 100
    while monotonic() < deadline:
        state = client.get(url).json()
        if state["status"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        sleep(0.25)
    assert state["status"] == "SUCCEEDED", state
    assert state["attempts"] == 2
    with engine().connect() as connection:
        attempts = connection.execute(select(t.attempts).where(t.attempts.c.job_id == job["id"]).order_by(t.attempts.c.number)).mappings().all()
        count = connection.scalar(select(func.count()).select_from(t.runs).where(t.runs.c.job_id == job["id"]))
    assert attempts[0]["outcome"] == "RETRY" and attempts[0]["error_code"] == "WORKER_LOST"
    assert attempts[1]["outcome"] == "SUCCEEDED" and attempts[1]["worker_id"] != attempts[0]["worker_id"]
    assert count == 1 and client.get(url + "/results").status_code == 200
    event = next(item for item in client.get(url + "/events").json()["items"] if item["event"] == "REQUEUED")
    print(json.dumps({"job_id":job["id"],"attempts":2,"published_runs":count,"recovery_event":event["event"]}), flush=True)
"""


def docker(*args):
    subprocess.run([*COMPOSE, *args], check=True, timeout=45)


def await_line(process, prefix):
    for line in process.stdout:
        if line.startswith(prefix):
            return line.strip()
        print(line, end="")
    raise RuntimeError("Fixture stopped before " + prefix)


if __name__ == "__main__":
    paused = False
    process = None
    try:
        process = subprocess.Popen(
            [*COMPOSE, "run", "--rm", "--no-deps", "-T", "backend-tests", "python", "-u", "-c", FIXTURE],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
        )
        await_line(process, "READY")
        docker("pause", "worker")
        paused = True
        process.stdin.write("submit\n")
        process.stdin.flush()
        await_line(process, "QUEUED")
        docker("unpause", "worker")
        paused = False
        await_line(process, "CLAIMED")
        started = perf_counter()
        docker("kill", "-s", "SIGKILL", "worker")
        process.stdin.write("released\n")
        process.stdin.flush()
        docker("up", "-d", "--wait", "worker")
        result = json.loads(await_line(process, "{"))
        assert process.wait(timeout=8) == 0
        print(json.dumps({**result, "kill_to_result_seconds": round(perf_counter() - started, 3)}))
    finally:
        if paused:
            docker("unpause", "worker")
        if process is not None and process.poll() is None:
            process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.terminate()
        subprocess.run([*COMPOSE, "up", "-d", "--wait", "worker"], check=False, stdin=subprocess.DEVNULL)

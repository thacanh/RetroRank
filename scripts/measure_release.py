import json
import statistics
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from time import perf_counter

from app.config import settings
from app.db import engine
from sqlalchemy import text
from tests.test_mysql_api import PASSWORD, login, make_client, register

BASE = '/api/v1'
READ_ROUTES = (
    BASE + '/benchmark/overview',
    BASE + '/benchmark/summary?protocol_id=primary&cohort=common_covered&kind=performance',
    BASE + '/benchmark/reactions/45033',
)


def summarize(timings):
    ordered = sorted(timings)
    return {'count': len(ordered), 'p50_ms': round(statistics.median(ordered), 3), **{
        f'p{n}_ms': round(ordered[(n * len(ordered) + 99) // 100 - 1], 3) for n in (95, 99)
    }}


def observed_resources():
    root = Path('/sys/fs/cgroup')
    cpu = dict(line.split() for line in (root / 'cpu.stat').read_text().splitlines())
    with engine().connect() as db:
        counters = dict(db.execute(text("SHOW GLOBAL STATUS WHERE Variable_name IN "
                                        "('Threads_connected','Threads_running','Innodb_buffer_pool_reads')")).all())
    return {'cpu_usage_usec': int(cpu['usage_usec']), 'memory_current_bytes': int((root / 'memory.current').read_text()),
            'memory_peak_bytes': int((root / 'memory.peak').read_text()), 'mysql': counters}


def read_workload(users):
    gate = Barrier(users + 1, timeout=90)
    measure = Barrier(users + 1, timeout=30)

    def reader(_):
        with make_client() as client:
            email, _ = register(client)
            assert login(client, email).status_code == 200
            for route in READ_ROUTES:
                assert client.get(route).status_code == 200
            gate.wait()
            measure.wait()
            records = []
            for _ in range(20):
                for route in READ_ROUTES:
                    start = perf_counter()
                    response = client.get(route, timeout=15)
                    records.append((route, response.status_code, (perf_counter() - start) * 1000))
            return records

    with ThreadPoolExecutor(users) as pool:
        runners = [pool.submit(reader, i) for i in range(users)]
        gate.wait()
        before = observed_resources()
        start = perf_counter()
        measure.wait()
        all_rows = [row for runner in runners for row in runner.result(timeout=120)]
        elapsed = perf_counter() - start
        after = observed_resources()
    status = {code: sum(row[1] == code for row in all_rows) for code in sorted({row[1] for row in all_rows})}
    return {'users': users, 'requests': len(all_rows), 'responses': status, 'seconds': round(elapsed, 3),
            'requests_per_second': round(len(all_rows) / elapsed, 3),
            'asgi_cgroup_before': before, 'asgi_cgroup_after': after,
            'asgi_cpu_percent_one_core': round((after['cpu_usage_usec'] - before['cpu_usage_usec']) / elapsed / 10000, 2),
            'route_latency': {route: summarize([row[2] for row in all_rows if row[0] == route]) for route in READ_ROUTES}}


def authentication():
    timings = []
    for _ in range(30):
        with make_client() as client:
            address, _ = register(client)
            started = perf_counter()
            result = client.post(BASE + '/auth/login', json={'email': address, 'password': PASSWORD})
            assert result.status_code == 200
            timings.append((perf_counter() - started) * 1000)
    return summarize(timings)


if __name__ == '__main__':
    assert settings().allow_test_db and settings().db_name == 'retrorank_m1_test'
    print(json.dumps({'auth': authentication(), 'read_load': [read_workload(n) for n in (1, 5, 10)]}))

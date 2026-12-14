import json
import statistics
import time
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select

from app.config import settings
from app.db import engine
from app.jobs import tables
from tests.test_checkpoint_queue import enqueue, payload
from tests.test_mysql_api import login, make_client, register


def quantiles(samples):
    ordered = sorted(samples)
    return {
        "count": len(samples),
        "p50_ms": round(statistics.median(samples), 3),
        "p95_ms": round(ordered[(95 * len(ordered) + 99) // 100 - 1], 3),
    }


def measure(index, count):
    with make_client() as client:
        address, _ = register(client)
        assert login(client, address).status_code == 200
        request = payload(client)
        sample = []
        for _ in range(count):
            start = time.perf_counter()
            job = enqueue(client, request)
            create_ms = (time.perf_counter() - start) * 1000
            path = "/api/v1/jobs/" + job["id"]
            deadline = time.monotonic() + 30
            while True:
                if time.monotonic() > deadline:
                    raise TimeoutError(job["id"])
                state = client.get(path).json()
                if state["status"] == "SUCCEEDED":
                    break
                assert state["status"] not in {"FAILED", "CANCELLED"}, state
                time.sleep(0.04)
            start_result = time.perf_counter()
            result = client.get(path + "/results")
            result_ms = (time.perf_counter() - start_result) * 1000
            assert result.status_code == 200
            run = result.json()["runs"][0]
            assert len(run["rankings"]) == 9 and run["reference_rank"] == run["frozen_reference_rank"]
            with engine().connect() as db:
                row = db.execute(select(tables.jobs).where(tables.jobs.c.id == job["id"])).mappings().one()
                matching = db.scalar(select(func.count()).select_from(tables.runs).where(tables.runs.c.job_id == job["id"]))
                assert matching == 1
            sample.append({
                "job": job["id"], "client": index, "create_ms": create_ms, "result_ms": result_ms,
                "queue_ms": (row["started_at"] - row["created_at"]).total_seconds() * 1000,
                "end_to_end_ms": (row["finished_at"] - row["created_at"]).total_seconds() * 1000,
                "inference_ms": run["runtime_ms"], "candidates": len(run["rankings"]),
            })
        return sample


def measure_reads():
    with make_client() as client:
        address, _ = register(client)
        assert login(client, address).status_code == 200
        request = payload(client)
        jobs = [enqueue(client, request) for _ in range(2)]
        deadline = time.monotonic() + 25
        for job in jobs:
            path = '/api/v1/jobs/' + job['id']
            while client.get(path).json()['status'] != 'SUCCEEDED':
                if time.monotonic() > deadline:
                    raise TimeoutError(job['id'])
                time.sleep(0.04)
        model_id = client.get(path + '/results').json()['runs'][0]['model_id']
        filters = {'reaction_id': 45033, 'limit': 1}
        cursor = client.get('/api/v1/jobs', params=filters).json()['next_cursor']
        assert cursor
        routes = {
            'ranking_analysis': (path + '/results', {}),
            'feature_inspection': (f'{path}/features/{model_id}/1', {}),
            'export_default_json': (path + '/export', {'format': 'json'}),
            'export_features_csv': (path + '/export', {'format': 'csv', 'include_features': 'true'}),
            'history_second_page': ('/api/v1/jobs', {**filters, 'cursor': cursor}),
        }
        output = {}
        for key, (route, params) in routes.items():
            samples = []
            for _ in range(31):
                started = time.perf_counter()
                response = client.get(route, params=params)
                samples.append((time.perf_counter() - started) * 1000)
                assert response.status_code == 200, response.text
            output[key] = {'first_ms': round(samples[0], 3), **quantiles(samples[1:])}
        return output


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('--advanced', action='store_true')
    options = parser.parse_args()
    assert settings().allow_test_db and settings().db_name == "retrorank_m1_test"
    first = measure(0, 1)
    started = time.perf_counter()
    with ThreadPoolExecutor(3) as pool:
        warm = [job for group in pool.map(lambda index: measure(index, 6), range(1, 4)) for job in group]
    elapsed = time.perf_counter() - started
    report = {
        "first": first[0], "warm": {key: quantiles([item[key] for item in warm]) for key in (
            "create_ms", "result_ms", "queue_ms", "end_to_end_ms", "inference_ms",
        )}, "warm_wall_seconds": round(elapsed, 3), "warm_jobs_per_second": round(len(warm) / elapsed, 3),
        "job_ids": [item["job"] for item in first + warm],
    }
    if options.advanced:
        report["serial_route_reads"] = measure_reads()
    print(json.dumps(report))

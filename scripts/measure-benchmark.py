import json
from math import ceil
from statistics import median
from time import perf_counter

from sqlalchemy import event, text

from app.config import settings
from app.db import database_status, engine
from tests.test_mysql_api import login, make_client, register

SCENARIOS = {
    "overview": "/overview",
    "comparison": "/summary?protocol_id=primary&cohort=own_covered&kind=performance&metric=top1",
    "transfer": "/summary?protocol_id=primary&cohort=common_covered&kind=transfer&metric=top1",
    "reaction_page": "/reactions?pool=historical&covered=true&cursor=45033&limit=20",
    "reaction_detail": "/reactions/45033?seed=42",
}

assert settings().allow_test_db and settings().db_name == "retrorank_m1_test"
db_engine = engine()
version, revision = database_status()
print(json.dumps({"mysql": version, "alembic": revision}))

statements = []


def capture(_connection, _cursor, statement, parameters, _context, _executemany):
    if statement.lstrip().upper().startswith("SELECT"):
        statements.append((statement, parameters))


with make_client() as client:
    email, _ = register(client)
    assert login(client, email).status_code == 200
    for name, path in SCENARIOS.items():
        url = "/api/v1/benchmark" + path
        assert client.get(url).status_code == 200
        statements.clear()
        event.listen(db_engine, "before_cursor_execute", capture)
        try:
            assert client.get(url).status_code == 200
        finally:
            event.remove(db_engine, "before_cursor_execute", capture)
        samples = []
        for _ in range(25):
            start = perf_counter()
            response = client.get(url)
            samples.append((perf_counter() - start) * 1000)
            assert response.status_code == 200
        print(json.dumps({
            "scenario": name, "samples": len(samples),
            "median_ms": round(median(samples), 2),
            "p95_ms": round(sorted(samples)[ceil(len(samples) * 0.95) - 1], 2),
            "select_queries": len(statements), "response_bytes": len(response.content),
        }))
        with db_engine.connect() as connection:
            for statement, params in statements:
                if "JOIN" not in statement:
                    continue
                rows = connection.exec_driver_sql("EXPLAIN " + statement, params).mappings()
                print(json.dumps({"query_plan": name, "steps": [
                    {key: row[key] for key in ("table", "type", "key", "rows", "Extra")} for row in rows
                ]}, default=str))

with db_engine.connect() as connection:
    tables = connection.execute(text(
        "SELECT table_name, data_length + index_length FROM information_schema.tables "
        "WHERE table_schema = DATABASE() AND table_name NOT IN "
        "('alembic_version', 'users', 'auth_sessions', 'audit_events', 'rate_limit_buckets')"
    )).all()
    total = sum(size for _, size in tables)
    print(json.dumps({"research_tables": len(tables), "research_bytes": total, "per_table": dict(tables)}))

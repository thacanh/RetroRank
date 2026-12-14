import csv
import io
from copy import copy

import pytest
from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError

from app.benchmark import tables as t
from app.config import settings
from app.db import engine
from tests.test_mysql_api import admin_client, login, make_client, register

pytestmark = pytest.mark.integration
BASE = "/api/v1/benchmark"
ADMIN = "/api/v1/admin/artifacts"


@pytest.fixture
def reader():
    assert settings().allow_test_db and settings().db_name == "retrorank_m1_test"
    with make_client() as client:
        address, _ = register(client)
        assert login(client, address).status_code == 200
        yield client


def get(client, endpoint, **filters):
    response = client.get(BASE + endpoint, params=filters)
    assert response.status_code == 200, response.text
    return response.json()


def test_registry_roles_and_immutable_http_routes(reader):
    with make_client() as anonymous:
        assert anonymous.get(BASE + "/overview").status_code == 401
        assert anonymous.get(ADMIN).status_code == 401
    assert reader.get(ADMIN).status_code == 403
    assert reader.get(ADMIN + "/import-runs").status_code == 403
    assert reader.post(BASE + "/summary", json={}).status_code == 405
    with admin_client() as admin:
        artifacts = admin.get(ADMIN).json()["items"]
        assert len(artifacts) == 6
        imported = [item for item in artifacts if item["import_status"] == "IMPORTED"]
        assert len(imported) == 2
        assert all(item["observed_checksum"] == item["expected_checksum"] for item in imported)
        runs = admin.get(ADMIN + "/import-runs").json()["items"]
        assert any(
            run["status"] == "PUBLISHED" and run["counts"]["published"] == 469704 for run in runs
        )
        assert admin.patch(ADMIN, json={}).status_code == 405
        assert admin.get(
            "/api/v1/admin/audit-events", params={"event_type": "BENCHMARK_IMPORT"}
        ).json()["items"]


def test_overview_counts_source_identities_and_denominators(reader):
    overview = get(reader, "/overview")
    assert overview["release"]["version"] == "0.1.0"
    assert overview["artifact_integrity"] == "VERIFIED"
    assert overview["release"]["counts"] == {
        "reactions": 3814,
        "candidate_lists": 15256,
        "candidate_entries": 140386,
        "reference_ranking_records": 305120,
        "metrics": 4768,
        "model_metadata": 360,
        "pools": 4,
        "protocols": 5,
        "seeds": 20,
        "full_test_reactions": 5004,
        "covered": 3814,
    }
    assert [row["source_code"] for row in overview["pools"]] == [
        "historical_cap10",
        "aizynthfinder_only",
        "localretro_only",
        "merged",
    ]
    assert [row["covered_reactions"] for row in overview["pools"]] == [3985, 4012, 4462, 4584]
    assert all(
        row["coverage"] == pytest.approx(row["covered_reactions"] / 5004)
        for row in overview["pools"]
    )
    assert {row["code"] for row in overview["protocols"]} == {"primary", "n2", "n3", "s4", "n4"}
    assert {row["code"]: row["reactions"] for row in overview["cohorts"]} == {
        "full_test": 5004,
        "own_covered": None,
        "common_covered": 3814,
    }


def test_frozen_effect_transfer_and_conditioning(reader):
    response = get(reader, "/summary", kind="increment", metric="top1", pool="historical")
    effects = {row["ci"]["method"]: row for row in response["metrics"]}
    crossed = effects["crossed-product-seed-bootstrap"]
    assert crossed["value"] == pytest.approx(0.006700125470514429, abs=1e-13)
    assert (crossed["ci"]["low"], crossed["ci"]["high"]) == pytest.approx(
        (0.0011166875784190714, 0.012283877038895856),
        abs=1e-13,
    )
    assert crossed["unit"] == "PROPORTION_DIFFERENCE" and crossed["n_reactions"] == 3985
    transfer = get(
        reader, "/summary", kind="transfer", metric="top1", cohort="common_covered", pool="merged"
    )
    crossed = next(
        row
        for row in transfer["metrics"]
        if row["ci"]["method"] == "crossed-product-seed-bootstrap"
    )
    assert [crossed["value"], crossed["ci"]["low"], crossed["ci"]["high"]] == pytest.approx(
        [-0.016098584163607762, -0.026088424901747766, -0.006358154421384066],
        abs=1e-13,
    )
    assert (crossed["n_reactions"], crossed["comparison_pool_code"]) == (3814, "historical")
    arms = {"kind": "performance", "metric": "mrr", "pool": "historical", "seed": 42}
    values = []
    for cohort, count in [("full_test", 5004), ("own_covered", 3985), ("common_covered", 3814)]:
        item = next(
            row
            for row in get(reader, "/summary", cohort=cohort, **arms)["metrics"]
            if row["arm"] == "baseline"
        )
        assert (item["n_reactions"], item["seed"], item["ci"], item["unit"]) == (
            count,
            42,
            None,
            "PROPORTION",
        )
        values.append(item["value"])
    assert values[0] == pytest.approx(values[1] * 3985 / 5004)
    absent = get(reader, "/summary", protocol_id="n2", cohort="full_test", **arms)
    assert absent["availability"] == "NOT_AVAILABLE_FOR_FILTERS" and absent["metrics"] == []
    cross = get(
        reader,
        "/summary",
        protocol_id="n2",
        cohort="common_covered",
        kind="cross_inference",
        metric="top1",
    )
    assert cross["metrics"] and all(item["comparison_pool_code"] for item in cross["metrics"])


def test_reaction_search_keyset_and_frozen_reference(reader):
    first = get(reader, "/reactions", limit=4, pool="historical", covered="true")
    second = get(
        reader,
        "/reactions",
        limit=4,
        pool="historical",
        covered="true",
        cursor=first["next_cursor"],
    )
    assert first["items"][-1]["reaction_id"] < second["items"][0]["reaction_id"]
    reverse = get(reader, "/reactions", limit=4, order="desc")
    assert reverse["items"][0]["reaction_id"] > reverse["items"][-1]["reaction_id"]
    detail = get(reader, "/reactions/45033/comparison", seed=42)
    historical = detail["lists"][0]
    assert detail["cohort"] == "common_covered" and len(detail["lists"]) == 4
    assert historical["reference_ranks"] == {
        "seed": 42,
        "prior_rank": 1,
        "baseline_rank": 1,
        "augmented_rank": 1,
    }
    assert (
        historical["ranking_availability"] == "REFERENCE_ONLY"
        and len(historical["candidates"]) == 9
    )
    assert "augmented_score" not in historical["candidates"][0]
    assert {row["locator"] for row in detail["provenance"]} == {"reaction_id=45033"}
    missing = get(reader, "/reactions/45033", protocol_id="n2")
    assert all(item["reference_ranks"] is None for item in missing["lists"])
    for endpoint, status in [
        ("/reactions/4294967295", 404),
        ("/reactions/invalid", 422),
        ("/reactions?limit=101", 422),
        ("/reactions?covered=true", 422),
        ("/reactions?protocol_id=n2", 422),
        ("/summary?protocol_id=unknown", 422),
        ("/summary?seed=999", 422),
    ]:
        assert reader.get(BASE + endpoint).status_code == status


def test_export_preserves_filters_units_and_provenance(reader):
    filters = {"cohort": "common_covered", "metric": "top1", "kind": "transfer", "pool": "merged"}
    json_export = reader.get(BASE + "/exports", params={**filters, "format": "json"})
    response = reader.get(BASE + "/exports", params={**filters, "format": "csv"})
    assert json_export.status_code == response.status_code == 200
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert len(rows) == len(json_export.json()["metrics"]) == 2
    assert json_export.json()["filters"]["cohort"] == "common_covered"
    assert response.headers["content-disposition"].endswith('common_covered.csv"')
    for row in rows:
        assert row["release_version"] == "0.1.0" and row["unit"] == "PROPORTION_DIFFERENCE"
        assert (
            row["source_member"] and row["cohort_definition"] and len(row["artifact_sha256"]) == 64
        )


def test_schema_constraints_and_unpublished_rows_are_invisible(reader):
    with engine().connect() as db:
        counts = [
            db.scalar(select(func.count()).select_from(item))
            for item in (t.reactions, t.lists, t.candidates, t.ranks, t.metrics)
        ]
        assert counts == [3814, 15256, 140386, 305120, 4768]
        original = dict(
            db.execute(select(t.releases).where(t.releases.c.status == "PUBLISHED"))
            .mappings()
            .one()
        )
        staged = copy(original)
        staged.pop("id")
        staged.update(version="test-rollback", status="DISCOVERED", published_at=None)
        created = db.execute(insert(t.releases).values(staged)).inserted_primary_key[0]
        assert reader.get(BASE + "/overview", params={"release_id": created}).status_code == 404
        with pytest.raises(IntegrityError):
            db.execute(insert(t.releases).values(staged))
        sample = dict(db.execute(select(t.candidates).limit(1)).mappings().one())
        with pytest.raises(IntegrityError):
            db.execute(insert(t.candidates).values(sample))
        with pytest.raises(IntegrityError):
            db.execute(insert(t.candidates).values({**sample, "list_id": 2**63}))
        db.rollback()
        assert not db.scalar(select(t.releases.c.id).where(t.releases.c.version == "test-rollback"))
    assert get(reader, "/overview")["release"]["id"] == str(original["id"])

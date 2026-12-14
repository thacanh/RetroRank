from collections import defaultdict
from datetime import UTC, datetime
from math import isclose

from sqlalchemy import select

from app.benchmark import repository as repo
from app.benchmark import tables as t
from app.benchmark.schemas import (
    ArtifactView,
    CandidateView,
    CohortView,
    Interval,
    MetricView,
    Overview,
    PoolDetail,
    PoolView,
    ProtocolView,
    Provenance,
    ReactionDetail,
    ReactionPreview,
    ReferenceRanks,
    ReleaseView,
    RunView,
    Summary,
)
from app.db import sessions
from app.errors import ApiError
from app.schemas import Page


def released(entry):
    return ReleaseView.model_validate(
        {
            **entry,
            "id": str(entry["id"]),
            "published_at": entry["published_at"].replace(tzinfo=UTC)
            if entry["published_at"]
            else None,
        }
    )


def protocol_view(entry):
    return ProtocolView.model_validate({**entry, "reaction_detail": entry["code"] == "primary"})


def all_releases():
    with sessions()() as db:
        return [released(entry) for entry in repo.release_list(db)]


def overview(release_id):
    with sessions()() as db:
        entry = repo.release(db, release_id)
        identifier = entry["id"]
        checks = (
            db.execute(
                select(t.artifacts.c.verification_status).where(
                    t.artifacts.c.release_id == identifier,
                    t.artifacts.c.import_status == "IMPORTED",
                )
            )
            .scalars()
            .all()
        )
        pool_views = []
        for item in repo.pool_summary(db, identifier):
            count = round(item["estimate"] * item["n_reactions"])
            if not isclose(item["estimate"], count / item["n_reactions"]):
                raise RuntimeError("Published coverage numerator mismatch")
            pool_views.append(
                PoolView.model_validate(
                    {
                        **item,
                        "covered_reactions": count,
                        "coverage": item["estimate"],
                        "full_test_reactions": item["n_reactions"],
                    }
                )
            )
        return Overview(
            release=released(entry),
            pools=pool_views,
            protocols=[protocol_view(e) for e in repo.scoped(db, t.protocols, identifier)],
            cohorts=[CohortView.model_validate(e) for e in repo.scoped(db, t.cohorts, identifier)],
            artifact_integrity="VERIFIED"
            if checks and set(checks) == {"VERIFIED"}
            else "CHECK_REQUIRED",
            reaction_detail_cohort="common_covered",
        )


def summary(release_id, protocol, cohort, pool, seed, kind, metric):
    with sessions()() as db:
        entry = repo.release(db, release_id)
        proto, population, chosen_pool = repo.handles(db, entry["id"], protocol, cohort, pool)
        if seed is not None and seed not in proto["seeds"]:
            raise ApiError(422, "BENCHMARK_SEED_INVALID", "Seed không thuộc protocol đã chọn.")
        rows = repo.metric_rows(
            db,
            entry["id"],
            proto["id"],
            population["id"],
            seed,
            chosen_pool["id"] if chosen_pool else None,
            kind,
            metric,
        )
        results = [
            MetricView(
                **item,
                metric_key=item["key_hash"].hex(),
                value=item["estimate"],
                ci=Interval(
                    low=item["ci_low"], high=item["ci_high"], method=item["ci_method"], level=0.95
                )
                if item["ci_method"]
                else None,
                provenance=Provenance(
                    artifact_code=item["artifact_code"],
                    artifact_sha256=item["artifact_sha256"],
                    member=item["source_member"],
                    locator=item["source_locator"],
                ),
            ).model_copy(update={"seed": item["seed"] or None})
            for item in rows
        ]
        return Summary(
            release=released(entry),
            protocol=protocol_view(proto),
            cohort=CohortView.model_validate(population),
            metrics=results,
            availability="AVAILABLE" if results else "NOT_AVAILABLE_FOR_FILTERS",
            seed=seed,
            pool=pool,
        )


def reactions(release_id, limit, cursor, exact, pool, covered, protocol, reverse):
    with sessions()() as db:
        entry = repo.release(db, release_id)
        proto, _, chosen = repo.handles(db, entry["id"], protocol, "common_covered", pool)
        if proto["code"] != "primary":
            raise ApiError(
                422,
                "REACTION_SCOPE_UNAVAILABLE",
                "Chi tiết Compact chỉ được nhập cho protocol Primary.",
            )
        records = repo.reaction_rows(
            db,
            entry["id"],
            limit,
            cursor,
            exact,
            chosen["id"] if chosen else None,
            covered,
            reverse,
        )
        return page(records, limit, ReactionPreview, "reaction_id")


def detail(release_id, reaction_id, protocol, seed):
    with sessions()() as db:
        entry = repo.release(db, release_id)
        proto, _, _ = repo.handles(db, entry["id"], protocol, "common_covered", None)
        if seed not in proto["seeds"]:
            raise ApiError(422, "BENCHMARK_SEED_INVALID", "Seed không thuộc protocol đã chọn.")
        target = repo.reaction_detail(db, entry["id"], reaction_id)
        lists, candidates = repo.list_details(db, entry["id"], target["id"], proto["id"], seed)
        by_list = defaultdict(list)
        for candidate in candidates:
            by_list[candidate["list_id"]].append(CandidateView.model_validate(candidate))
        return ReactionDetail(
            reaction_id=target["source_reaction_id"],
            reaction_class=target["reaction_class"],
            product_smiles=target["product_smiles"],
            canonical_product=target["canonical_product"],
            recorded_reference=target["reference_smiles"],
            reference_identity=target["reference_identity"],
            split=target["split"],
            release=released(entry),
            cohort="common_covered",
            protocol=protocol,
            lists=[
                PoolDetail(
                    pool_code=item["pool_code"],
                    benchmark_list_id=str(item["id"]) if item["id"] is not None else None,
                    status=item["status"] or "MISSING",
                    prior_semantics=item["prior_semantics"],
                    covered=item["covered"],
                    candidates=by_list[item["id"]],
                    reference_ranks=ReferenceRanks.model_validate(item)
                    if item["seed"] is not None
                    else None,
                    ranking_availability="REFERENCE_ONLY"
                    if item["seed"] is not None
                    else "NOT_IMPORTED_FOR_PROTOCOL",
                )
                for item in lists
            ],
            provenance=[
                Provenance.model_validate(item)
                for item in repo.compact_provenance(db, entry["id"], reaction_id)
            ],
        )


def page(records, limit, model, key="id"):
    more = len(records) > limit
    return Page[model](
        items=[
            model.model_validate(
                {
                    **{
                        field: value.replace(tzinfo=UTC) if isinstance(value, datetime) else value
                        for field, value in item.items()
                    },
                    "id": str(item[key]),
                }
            )
            for item in records[:limit]
        ],
        next_cursor=str(records[limit - 1][key]) if more else None,
        has_more=more,
    )


def artifact_registry(limit, cursor):
    with sessions()() as db:
        return page(repo.admin_page(db, t.artifacts, limit, cursor), limit, ArtifactView)


def runs(limit, cursor):
    with sessions()() as db:
        return page(repo.admin_page(db, t.import_runs, limit, cursor), limit, RunView)

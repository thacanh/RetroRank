import csv
import io
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query
from fastapi.responses import Response

from app.auth.dependencies import AdminUser, CurrentUser
from app.benchmark import service
from app.benchmark.schemas import (
    ArtifactView,
    Overview,
    PoolView,
    ProtocolView,
    ReactionDetail,
    ReactionPreview,
    ReleaseView,
    RunView,
    Summary,
)
from app.schemas import Page

router = APIRouter(prefix="/benchmark", tags=["Benchmark Replay"])
admin_router = APIRouter(prefix="/admin/artifacts", tags=["Artifact registry"])

ReleaseId = Annotated[int | None, Query(ge=1, le=9007199254740991)]
Cursor = Annotated[int | None, Query(ge=0, le=4294967295)]
Seed = Annotated[int | None, Query(ge=1, le=65535)]
Protocol = Literal["primary", "n2", "n3", "s4", "n4"]
Cohort = Literal["full_test", "own_covered", "common_covered"]
Pool = Literal["historical", "anchored_aiz", "localretro", "merged"]
Kind = Literal["coverage", "performance", "increment", "transfer", "cross_inference"]
Metric = Literal["coverage", "top1", "top3", "top5", "top10", "mrr"]


@router.get("/releases")
def releases(principal: CurrentUser) -> list[ReleaseView]:
    return service.all_releases()


@router.get("/overview")
def overview(principal: CurrentUser, release_id: ReleaseId = None) -> Overview:
    return service.overview(release_id)


@router.get("/pools")
def pools(principal: CurrentUser, release_id: ReleaseId = None) -> list[PoolView]:
    return service.overview(release_id).pools


@router.get("/protocols")
def protocols(principal: CurrentUser, release_id: ReleaseId = None) -> list[ProtocolView]:
    return service.overview(release_id).protocols


@router.get("/summary")
def summary(
    principal: CurrentUser,
    release_id: ReleaseId = None,
    protocol_id: Protocol = "primary",
    cohort: Cohort = "own_covered",
    pool: Pool | None = None,
    seed: Seed = None,
    kind: Kind | None = None,
    metric: Metric | None = None,
) -> Summary:
    return service.summary(release_id, protocol_id, cohort, pool, seed, kind, metric)


@router.get("/reactions")
def reactions(
    principal: CurrentUser,
    release_id: ReleaseId = None,
    protocol_id: Protocol = "primary",
    pool: Pool | None = None,
    covered: bool | None = None,
    reaction_id: Cursor = None,
    cursor: Cursor = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    order: Literal["asc", "desc"] = "asc",
) -> Page[ReactionPreview]:
    return service.reactions(
        release_id, limit, cursor, reaction_id, pool, covered, protocol_id, order == "desc"
    )


@router.get("/reactions/{reaction_id}")
@router.get("/reactions/{reaction_id}/comparison")
def reaction(
    principal: CurrentUser,
    reaction_id: Annotated[int, Path(ge=0, le=4294967295)],
    release_id: ReleaseId = None,
    protocol_id: Protocol = "primary",
    seed: Annotated[int, Query(ge=1, le=65535)] = 42,
) -> ReactionDetail:
    return service.detail(release_id, reaction_id, protocol_id, seed)


def spreadsheet_safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


@router.get("/exports")
def export(
    principal: CurrentUser,
    release_id: ReleaseId = None,
    protocol_id: Protocol = "primary",
    cohort: Cohort = "own_covered",
    pool: Pool | None = None,
    seed: Seed = None,
    kind: Kind | None = None,
    metric: Metric | None = None,
    format: Literal["csv", "json"] = "csv",
) -> Response:
    result = service.summary(release_id, protocol_id, cohort, pool, seed, kind, metric)
    filters = dict(
        protocol_id=protocol_id, cohort=cohort, pool=pool, seed=seed, kind=kind, metric=metric
    )
    filename = f"retrorank-{result.release.version}-{protocol_id}-{cohort}.{format}"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    if format == "json":
        import json

        return Response(
            json.dumps({**result.model_dump(mode="json"), "filters": filters}, ensure_ascii=False),
            media_type="application/json",
            headers=headers,
        )
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "release_version",
            "doi",
            "protocol",
            "cohort",
            "cohort_definition",
            "filter_pool",
            "filter_seed",
            "filter_kind",
            "filter_metric",
            "availability",
            "pool",
            "comparison_pool",
            "kind",
            "metric",
            "arm",
            "seed",
            "n_seeds",
            "n_reactions",
            "value",
            "unit",
            "ci_low",
            "ci_high",
            "ci_method",
            "ci_level",
            "source_kind",
            "artifact_sha256",
            "source_member",
            "source_locator",
        ]
    )
    prefix = [
        result.release.version,
        result.release.doi,
        protocol_id,
        cohort,
        result.cohort.definition,
        pool,
        seed,
        kind,
        metric,
        result.availability,
    ]
    if not result.metrics:
        writer.writerow([spreadsheet_safe(value) for value in prefix] + [None] * 17)
    for item in result.metrics:
        interval = (
            [item.ci.low, item.ci.high, item.ci.method, item.ci.level] if item.ci else [None] * 4
        )
        line = [
            *prefix,
            item.pool_code,
            item.comparison_pool_code,
            item.kind,
            item.metric,
            item.arm,
            item.seed,
            item.n_seeds,
            item.n_reactions,
            item.value,
            item.unit,
            *interval,
            item.source_kind,
            item.provenance.artifact_sha256,
            item.provenance.member,
            item.provenance.locator,
        ]
        writer.writerow([spreadsheet_safe(value) for value in line])
    return Response(output.getvalue(), media_type="text/csv", headers=headers)


@admin_router.get("")
def artifacts(
    principal: AdminUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Cursor = None,
) -> Page[ArtifactView]:
    return service.artifact_registry(limit, cursor)


@admin_router.get("/import-runs")
def import_runs(
    principal: AdminUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Cursor = None,
) -> Page[RunView]:
    return service.runs(limit, cursor)

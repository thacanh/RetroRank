from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Path, Query, Response
from pydantic import AwareDatetime

from app.auth.dependencies import AdminUser, CsrfUser, CurrentUser
from app.errors import ApiError
from app.jobs import inspection, service
from app.jobs.exports import encode_result
from app.jobs.schemas import (
    Capabilities,
    EventView,
    FeatureView,
    InputView,
    JobView,
    ModelView,
    Monitor,
    ProductLookup,
    ResultView,
    State,
    Submission,
    WorkerView,
)
from app.schemas import Page

router = APIRouter(tags=["Checkpoint inference"])
admin_router = APIRouter(prefix="/admin", tags=["Checkpoint operations"])
Identifier = Annotated[int, Path(ge=1, le=9007199254740991)]
Limit = Annotated[int, Query(ge=1, le=100)]
Reaction = Annotated[int | None, Query(ge=0, le=4294967295)]


@router.get("/capabilities")
def capabilities(principal: CurrentUser) -> Capabilities:
    return service.capabilities()


@router.get("/models")
def models(principal: CurrentUser, available: bool = False) -> list[ModelView]:
    return service.models(available_only=available)


@router.get("/models/{model_id}")
def model(principal: CurrentUser, model_id: Identifier) -> ModelView:
    if view := service.models(model_id=model_id):
        return view[0]
    raise ApiError(404, "MODEL_NOT_FOUND", "Không tìm thấy model.")


@router.get("/models/{model_id}/inputs")
def inputs(
    principal: CurrentUser,
    model_id: Identifier,
    reaction_id: Reaction = None,
    cursor: Reaction = None,
    limit: Limit = 20,
) -> Page[InputView]:
    return service.compatible_inputs(model_id, reaction_id, cursor, limit)


@router.post("/models/{model_id}/match-product")
def match_product(
    principal: CsrfUser,
    model_id: Identifier,
    data: ProductLookup,
    cursor: Reaction = None,
    limit: Limit = 20,
) -> Page[InputView]:
    return service.compatible_inputs(
        model_id, None, cursor, limit, canonical_product=data.canonical_product
    )


@router.post("/jobs", status_code=202, responses={200: {"model": JobView}})
def create_job(
    principal: CsrfUser,
    data: Submission,
    response: Response,
    key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=12, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    ],
) -> JobView:
    item, created = service.submit(principal, data, key)
    response.status_code = 202 if created else 200
    response.headers["Location"] = f"/api/v1/jobs/{item.id}"
    return item


@router.get("/jobs")
def list_jobs(
    principal: CurrentUser,
    status: State | None = None,
    job_id: UUID | None = None,
    model_id: Annotated[int | None, Query(ge=1, le=9007199254740991)] = None,
    after: AwareDatetime | None = None,
    before: AwareDatetime | None = None,
    cursor: UUID | None = None,
    limit: Limit = 20,
    reaction_id: Reaction = None,
) -> Page[JobView]:
    if after and before and after > before:
        raise ApiError(422, "VALIDATION_ERROR", "Ngày bắt đầu phải trước ngày kết thúc.")
    return service.list_jobs(
        principal,
        status,
        str(job_id) if job_id else None,
        model_id,
        after,
        before,
        str(cursor) if cursor else None,
        limit,
        reaction_id,
    )


@router.get("/jobs/{job_id}")
def job(principal: CurrentUser, job_id: UUID) -> JobView:
    return service.get(principal, str(job_id))


@router.get("/jobs/{job_id}/events")
def events(
    principal: CurrentUser,
    job_id: UUID,
    cursor: Annotated[int | None, Query(ge=1, le=9007199254740991)] = None,
    limit: Limit = 50,
) -> Page[EventView]:
    return service.events(principal, str(job_id), cursor, limit)


@router.post("/jobs/{job_id}/cancel")
def cancel(principal: CsrfUser, job_id: UUID) -> JobView:
    return service.mutate(principal, str(job_id))


@router.delete("/jobs/{job_id}", status_code=204)
def hide(principal: CsrfUser, job_id: UUID) -> Response:
    service.mutate(principal, str(job_id), hide=True)
    return Response(status_code=204)


@router.get("/jobs/{job_id}/results")
@router.get("/jobs/{job_id}/comparison")
def result(principal: CurrentUser, job_id: UUID) -> ResultView:
    return service.results(principal, str(job_id))


@router.get("/jobs/{job_id}/export")
def export(
    principal: CurrentUser,
    job_id: UUID,
    format: Literal["csv", "json"] = "json",
    include_features: bool = False,
) -> Response:
    result = service.results(principal, str(job_id))
    return encode_result(result, format, include_features)


@router.get("/jobs/{job_id}/features/{model_id}/{prior_rank}")
def features(
    principal: CurrentUser,
    job_id: UUID,
    model_id: Identifier,
    prior_rank: Annotated[int, Path(ge=1, le=10)],
) -> FeatureView:
    result = service.results(principal, str(job_id))
    for run in result.runs:
        if run.model_id == str(model_id) and any(
            row.prior_rank == prior_rank for row in run.rankings
        ):
            return inspection.feature_rows(result, run)[prior_rank - 1]
    raise ApiError(404, "FEATURE_CANDIDATE_NOT_FOUND", "Không tìm thấy ứng viên cho model này.")


@admin_router.get("/models")
def admin_models(principal: AdminUser) -> list[ModelView]:
    return service.models()


@admin_router.get("/workers")
def workers(principal: AdminUser) -> list[WorkerView]:
    return service.workers()


@admin_router.get("/jobs")
def monitor(
    principal: AdminUser, status: State | None = None, cursor: UUID | None = None, limit: Limit = 20
) -> Monitor:
    return service.monitor(status, str(cursor) if cursor else None, limit)

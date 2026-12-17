import json
import logging
from time import perf_counter
from uuid import uuid4

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException
from starlette.responses import Response

from app.admin.router import router as admin_router
from app.auth.router import router as auth_router
from app.benchmark.router import admin_router as registry_router
from app.benchmark.router import router as benchmark_router
from app.errors import (
    COMMON_RESPONSES,
    ApiError,
    api_error,
    database_error,
    http_error,
    unexpected_error,
    validation_error,
)
from app.health import router as health_router
from app.jobs.router import admin_router as job_admin_router
from app.jobs.router import router as jobs_router
from app.structures import router as structure_router
from app.users.router import router as users_router

logger = logging.getLogger("uvicorn.error")
app = FastAPI(
    title="RetroRank API",
    version="1.0.0",
    description="RetroRank accounts, Benchmark Replay and verified fixed-list Checkpoint Inference.",
    docs_url=None,
    redoc_url=None,
    openapi_url="/api/openapi.json",
    swagger_ui_oauth2_redirect_url=None,
)
app.add_exception_handler(ApiError, api_error)
app.add_exception_handler(RequestValidationError, validation_error)
app.add_exception_handler(HTTPException, http_error)
app.add_exception_handler(OperationalError, database_error)


@app.get("/api/docs", include_in_schema=False)
def swagger_docs() -> Response:
    return get_swagger_ui_html(
        openapi_url="/api/openapi.json",
        title="RetroRank API",
        swagger_js_url="/api-docs-assets/swagger-ui-bundle.js",
        swagger_css_url="/api-docs-assets/swagger-ui.css",
        swagger_favicon_url="/api-docs-assets/favicon-32x32.png",
        swagger_ui_parameters={"persistAuthorization": False},
    )


@app.middleware("http")
async def instrument(request: Request, call_next) -> Response:
    started = perf_counter()
    request.state.request_id = uuid4().hex
    exception_type = None
    try:
        response = await call_next(request)
    except Exception as exc:
        exception_type = type(exc).__name__
        response = await unexpected_error(request, exc)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["Cache-Control"] = "no-store"
    route = request.scope.get("route")
    fields = {
        "event": "http_request",
        "request_id": request.state.request_id,
        "method": request.method,
        "route": getattr(route, "path", None),
        "status": response.status_code,
        "duration_ms": round((perf_counter() - started) * 1000, 1),
    }
    if exception_type:
        fields["exception_type"] = exception_type
    logger.log(logging.ERROR if response.status_code >= 500 else logging.INFO, json.dumps(fields))
    return response


api = APIRouter(prefix="/api/v1", responses=COMMON_RESPONSES)
for router in (
    health_router,
    auth_router,
    users_router,
    admin_router,
    benchmark_router,
    registry_router,
    jobs_router,
    job_admin_router,
    structure_router,
):
    api.include_router(router)
app.include_router(api)

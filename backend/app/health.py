from fastapi import APIRouter
from sqlalchemy.exc import SQLAlchemyError

from app.db import database_status
from app.errors import ApiError
from app.schemas import HealthView, SystemView

router = APIRouter(prefix="/health", tags=["Health"])


def system_health() -> SystemView:
    try:
        version, revision = database_status()
    except (SQLAlchemyError, RuntimeError):
        return SystemView(
            status="unavailable",
            database="unavailable",
            database_version=None,
            schema_revision=None,
        )
    return SystemView(
        status="ready", database="ready", database_version=version, schema_revision=revision
    )


@router.get("/live")
def live() -> HealthView:
    return HealthView(status="live")


@router.get("/ready")
def ready() -> HealthView:
    if system_health().status != "ready":
        raise ApiError(503, "NOT_READY", "Ứng dụng đang chờ cơ sở dữ liệu và migration.")
    return HealthView(status="ready")

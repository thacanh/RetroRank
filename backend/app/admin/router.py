from typing import Annotated

from fastapi import APIRouter, Path, Query, Request

from app.admin.service import get_user, list_audit, list_users, update_user
from app.auth.dependencies import AdminCsrfUser, AdminUser
from app.errors import ApiError
from app.health import system_health
from app.models import AccountStatus, Role
from app.schemas import AdminUserView, AuditView, Page, Reason, StatusChange, SystemView

router = APIRouter(prefix="/admin", tags=["Administration"])
UserId = Annotated[str, Path(pattern=r"^[1-9][0-9]{0,19}$")]
Cursor = Annotated[str | None, Query(pattern=r"^[1-9][0-9]{0,19}$")]
Limit = Annotated[int, Query(ge=1, le=100)]


def decimal_id(value: str) -> int:
    number = int(value)
    if number > 2**64 - 1:
        raise ApiError(422, "VALIDATION_ERROR", "Mã định danh không hợp lệ.")
    return number


@router.get("/users")
def users(
    principal: AdminUser,
    cursor: Cursor = None,
    limit: Limit = 10,
    search: Annotated[str | None, Query(max_length=100)] = None,
    role: Role | None = None,
    status: AccountStatus | None = None,
) -> Page[AdminUserView]:
    return list_users(
        decimal_id(cursor) if cursor else None,
        limit,
        search.strip() if search else None,
        role,
        status,
    )


@router.get("/users/{user_id}")
def user_detail(user_id: UserId, principal: AdminUser) -> AdminUserView:
    return get_user(decimal_id(user_id))


@router.patch("/users/{user_id}/status")
def status_update(
    user_id: UserId,
    data: StatusChange,
    request: Request,
    principal: AdminCsrfUser,
) -> AdminUserView:
    return update_user(
        principal,
        decimal_id(user_id),
        request.state.request_id,
        data.reason_code,
        AccountStatus(data.status),
    )


@router.post("/users/{user_id}/sessions/revoke")
def sessions_revoke(
    user_id: UserId,
    data: Reason,
    request: Request,
    principal: AdminCsrfUser,
) -> AdminUserView:
    return update_user(
        principal, decimal_id(user_id), request.state.request_id, data.reason_code, None
    )


@router.get("/audit-events")
def audit_events(
    principal: AdminUser,
    cursor: Cursor = None,
    limit: Limit = 15,
    event_type: Annotated[str | None, Query(max_length=64)] = None,
) -> Page[AuditView]:
    return list_audit(decimal_id(cursor) if cursor else None, limit, event_type)


@router.get("/system")
def system(principal: AdminUser) -> SystemView:
    return system_health()

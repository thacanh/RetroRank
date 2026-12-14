from app.auth.service import Principal, locked_principal, user_view
from app.db import sessions, utc_now
from app.errors import ApiError
from app.jobs.queue import cancel_user_jobs
from app.models import AccountStatus, Outcome, Role, User
from app.repositories import audit, audit_page, revoke_sessions, user_by_id, users_page
from app.schemas import AdminUserView, AuditView, Page

_EVENTS = {
    "MODEL_REGISTERED",
    "JOB_CANCEL_REQUESTED",
    "JOB_HIDDEN",
    "ARTIFACT_VERIFIED",
    "BENCHMARK_IMPORT",
    "REGISTER",
    "LOGIN_SUCCESS",
    "LOGIN_FAILED",
    "LOGOUT",
    "LOGOUT_ALL",
    "PROFILE_UPDATED",
    "PASSWORD_CHANGED",
    "PASSWORD_CHANGE_FAILED",
    "ADMIN_CREATED",
    "USER_DISABLED",
    "USER_ENABLED",
    "USER_SESSIONS_REVOKED",
    "ADMIN_ACTION_DENIED",
}


def admin_view(user: User) -> AdminUserView:
    return AdminUserView(
        **user_view(user).model_dump(),
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def list_users(
    cursor: int | None,
    limit: int,
    search: str | None,
    role: Role | None,
    status: AccountStatus | None,
) -> Page[AdminUserView]:
    with sessions()() as db:
        rows = users_page(db, cursor, limit, search, role, status)
        more = len(rows) > limit
        return Page[AdminUserView](
            items=[admin_view(user) for user in rows[:limit]],
            next_cursor=str(rows[limit - 1].id) if more else None,
            has_more=more,
        )


def get_user(target_id: int) -> AdminUserView:
    with sessions()() as db:
        user = user_by_id(db, target_id)
        if not user:
            raise ApiError(404, "NOT_FOUND", "Không tìm thấy tài khoản.")
        return admin_view(user)


def update_user(
    principal: Principal,
    target_id: int,
    request_id: str,
    reason: str,
    status: AccountStatus | None,
) -> AdminUserView:
    denied = False
    with sessions().begin() as db:
        users = {
            user_id: user_by_id(db, user_id, lock=True)
            for user_id in sorted({principal.user_id, target_id})
        }
        admin = locked_principal(db, principal, users[principal.user_id])
        if admin.role != Role.ADMIN:
            raise ApiError(403, "FORBIDDEN", "Bạn không có quyền quản trị.")
        target = users[target_id]
        if target is None:
            raise ApiError(404, "NOT_FOUND", "Không tìm thấy tài khoản.")
        if target.role != Role.USER:
            audit(
                db,
                "ADMIN_ACTION_DENIED",
                request_id,
                actor=admin,
                target=target,
                outcome=Outcome.DENIED,
            )
            denied = True
        else:
            now = utc_now()
            if status is None:
                revoke_sessions(db, target.id, now)
                event_type = "USER_SESSIONS_REVOKED"
            else:
                target.status = status
                target.updated_at = now
                if status == AccountStatus.DISABLED:
                    revoke_sessions(db, target.id, now)
                    cancel_user_jobs(db, target.id)
                event_type = "USER_DISABLED" if status == AccountStatus.DISABLED else "USER_ENABLED"
            audit(db, event_type, request_id, actor=admin, target=target, reason=reason)
            return admin_view(target)
    if denied:
        raise ApiError(403, "ADMIN_TARGET_PROTECTED", "Không thể thay đổi tài khoản quản trị.")
    raise RuntimeError("Admin update ended without an outcome")


def list_audit(cursor: int | None, limit: int, event_type: str | None) -> Page[AuditView]:
    if event_type and event_type not in _EVENTS:
        raise ApiError(422, "VALIDATION_ERROR", "Loại sự kiện không hợp lệ.")
    with sessions()() as db:
        rows = audit_page(db, cursor, limit, event_type)
        more = len(rows) > limit
        return Page[AuditView](
            items=[
                AuditView(
                    id=str(row.id),
                    actor_user_id=str(row.actor_user_id) if row.actor_user_id else None,
                    actor_kind=row.actor_kind,
                    event_type=row.event_type,
                    target_type=row.target_type,
                    target_id=row.target_id,
                    outcome=row.outcome,
                    request_id=row.request_id,
                    metadata=row.metadata_json,
                    created_at=row.created_at,
                )
                for row in rows[:limit]
            ],
            next_cursor=str(rows[limit - 1].id) if more else None,
            has_more=more,
        )

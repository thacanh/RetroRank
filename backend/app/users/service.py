from app.auth.service import Principal, expired_session, locked_principal, user_view
from app.db import sessions, utc_now
from app.errors import ApiError
from app.models import Outcome
from app.repositories import audit, revoke_sessions, user_by_id
from app.schemas import PasswordChange, ProfileUpdate, UserView
from app.security import hash_password, verify_password


def update_profile(principal: Principal, data: ProfileUpdate, request_id: str) -> UserView:
    with sessions().begin() as db:
        user = locked_principal(db, principal)
        user.display_name = data.display_name
        audit(db, "PROFILE_UPDATED", request_id, actor=user, target=user)
        return user_view(user)


def change_password(principal: Principal, data: PasswordChange, request_id: str) -> None:
    requested = data.new_password.get_secret_value()
    current = data.current_password.get_secret_value()
    with sessions()() as db:
        found = user_by_id(db, principal.user_id)
        if not found:
            raise expired_session()
        previous_hash = found.password_hash

    if not verify_password(previous_hash, current):
        with sessions().begin() as db:
            user = locked_principal(db, principal)
            audit(
                db,
                "PASSWORD_CHANGE_FAILED",
                request_id,
                actor=user,
                target=user,
                outcome=Outcome.FAILURE,
            )
        raise ApiError(401, "INVALID_CURRENT_PASSWORD", "Mật khẩu hiện tại chưa đúng.")
    if current == requested:
        raise ApiError(422, "PASSWORD_UNCHANGED", "Mật khẩu mới phải khác mật khẩu hiện tại.")

    replacement = hash_password(requested)
    with sessions().begin() as db:
        user = locked_principal(db, principal)
        if user.password_hash != previous_hash:
            raise expired_session()
        now = utc_now()
        user.password_hash = replacement
        user.password_changed_at = now
        revoke_sessions(db, user.id, now)
        audit(db, "PASSWORD_CHANGED", request_id, actor=user, target=user)

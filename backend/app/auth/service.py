import hmac
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.rate_limit import release_success, reserve
from app.config import settings
from app.db import sessions, utc_now
from app.errors import ApiError
from app.models import AccountStatus, AuthSession, Outcome, Role, User
from app.repositories import audit, revoke_sessions, session_by_digest, user_by_email, user_by_id
from app.schemas import Credentials, RegisteredUser, Registration, UserView
from app.security import (
    DUMMY_HASH,
    digest,
    hash_password,
    normalize_email,
    random_token,
    session_active,
    valid_token,
    verify_password,
)


@dataclass(frozen=True)
class Principal:
    user: UserView
    user_id: int
    session_id: int
    csrf_hash: bytes


@dataclass(frozen=True)
class SessionGrant:
    user: UserView
    token: str
    csrf: str


def user_view(user: User) -> UserView:
    return UserView(
        id=str(user.id),
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        status=user.status,
    )


def is_duplicate_error(exc: IntegrityError) -> bool:
    return getattr(exc.orig, "args", (None,))[0] == 1062


def create_user(db: Session, data: Registration, password_hash: str, role: Role) -> User:
    email, canonical = normalize_email(data.email)
    user = User(
        email=email,
        email_normalized=canonical,
        display_name=data.display_name,
        password_hash=password_hash,
        role=role,
        status=AccountStatus.ACTIVE,
    )
    db.add(user)
    db.flush()
    return user


def register(data: Registration, ip: str, request_id: str) -> RegisteredUser:
    if not settings().signup_enabled:
        raise ApiError(403, "SIGNUP_DISABLED", "Đăng ký tài khoản đang tắt.")

    reserve([("register_ip", ip, 3600, 5)])
    password_hash = hash_password(data.password.get_secret_value())
    try:
        with sessions().begin() as db:
            user = create_user(db, data, password_hash, Role.USER)
            audit(db, "REGISTER", request_id, actor=user, target=user)
            return RegisteredUser(id=str(user.id), display_name=user.display_name)
    except IntegrityError as exc:
        if not is_duplicate_error(exc):
            raise
        with sessions().begin() as db:
            audit(db, "REGISTER", request_id, outcome=Outcome.FAILURE)
        raise ApiError(
            409, "REGISTRATION_UNAVAILABLE", "Không thể đăng ký bằng thông tin này."
        ) from None


def login(data: Credentials, ip: str, request_id: str, old_token: str | None) -> SessionGrant:
    _, canonical = normalize_email(data.email)
    reservations = reserve([("login_email", canonical, 900, 5), ("login_ip", ip, 900, 30)])
    with sessions()() as db:
        found = user_by_email(db, canonical)
        verified_hash = found.password_hash if found else DUMMY_HASH
        user_id = found.id if found else None
    password_ok = verify_password(verified_hash, data.password.get_secret_value())
    if password_ok and user_id is not None:
        with sessions().begin() as db:
            previous = (
                session_by_digest(db, digest("session", old_token))
                if old_token and valid_token(old_token)
                else None
            )
            ids = sorted({user_id, previous.user_id} if previous else {user_id})
            locked = {identity: user_by_id(db, identity, lock=True) for identity in ids}
            user = locked[user_id]
            if user and user.status == AccountStatus.ACTIVE and user.password_hash == verified_hash:
                now = utc_now()
                token, csrf = random_token(), random_token()
                if previous:
                    revoke_sessions(db, previous.user_id, now, previous.id)
                db.add(
                    AuthSession(
                        user_id=user.id,
                        token_hash=digest("session", token),
                        csrf_hash=digest("csrf", csrf),
                        created_at=now,
                        last_seen_at=now,
                        expires_at=now + timedelta(seconds=settings().session_absolute_seconds),
                    )
                )
                release_success(
                    db, [entry for entry in reservations if entry.scope == "login_email"]
                )
                audit(db, "LOGIN_SUCCESS", request_id, actor=user, target=user)
                return SessionGrant(user_view(user), token, csrf)
    with sessions().begin() as db:
        audit(db, "LOGIN_FAILED", request_id, outcome=Outcome.FAILURE)
    raise ApiError(401, "INVALID_CREDENTIALS", "Email hoặc mật khẩu không hợp lệ.")


def _active(user: User, auth_session: AuthSession) -> bool:
    return user.status == AccountStatus.ACTIVE and session_active(
        utc_now(),
        auth_session.last_seen_at,
        auth_session.expires_at,
        auth_session.revoked_at,
        settings().session_idle_seconds,
    )


def expired_session() -> ApiError:
    return ApiError(401, "SESSION_EXPIRED", "Phiên đã hết hiệu lực. Vui lòng đăng nhập lại.")


def authenticate(
    token: str | None, *, required: bool = True, touch: bool = True
) -> Principal | None:
    if token and valid_token(token):
        with sessions().begin() as db:
            row = db.execute(
                select(User, AuthSession)
                .join(AuthSession, User.id == AuthSession.user_id)
                .where(AuthSession.token_hash == digest("session", token))
            ).one_or_none()
            if row:
                user, auth_session = row
                if _active(user, auth_session):
                    now = utc_now()
                    cutoff = now - timedelta(
                        seconds=min(300, max(1, settings().session_idle_seconds // 2))
                    )
                    if touch and auth_session.last_seen_at <= cutoff:
                        db.execute(
                            update(AuthSession)
                            .where(
                                AuthSession.id == auth_session.id,
                                AuthSession.last_seen_at <= cutoff,
                                AuthSession.revoked_at.is_(None),
                            )
                            .values(last_seen_at=now)
                        )
                    return Principal(
                        user_view(user), user.id, auth_session.id, auth_session.csrf_hash
                    )
                if required:
                    raise expired_session()
    if required:
        raise ApiError(401, "AUTH_REQUIRED", "Vui lòng đăng nhập.")
    return None


def verify_csrf(principal: Principal, cookie: str | None, header: str | None) -> None:
    if (
        not cookie
        or not header
        or not valid_token(cookie)
        or not valid_token(header)
        or not hmac.compare_digest(cookie, header)
        or not hmac.compare_digest(principal.csrf_hash, digest("csrf", header))
    ):
        raise ApiError(403, "CSRF_INVALID", "Yêu cầu xác thực phiên không hợp lệ.")


def locked_principal(db: Session, principal: Principal, user: User | None = None) -> User:
    if user is None:
        user = user_by_id(db, principal.user_id, lock=True)
    auth_session = db.scalar(
        select(AuthSession)
        .where(
            AuthSession.id == principal.session_id,
            AuthSession.user_id == principal.user_id,
        )
        .with_for_update()
    )
    if not user or not auth_session or not _active(user, auth_session):
        raise expired_session()
    return user


def logout(principal: Principal, request_id: str, *, all_sessions: bool) -> None:
    with sessions().begin() as db:
        user = locked_principal(db, principal)
        revoke_sessions(db, user.id, utc_now(), None if all_sessions else principal.session_id)
        audit(db, "LOGOUT_ALL" if all_sessions else "LOGOUT", request_id, actor=user, target=user)

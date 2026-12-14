from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import (
    AccountStatus,
    ActorKind,
    AuditEvent,
    AuthSession,
    Outcome,
    Role,
    User,
)


def user_by_email(db: Session, canonical_email: str) -> User | None:
    return db.scalar(select(User).where(User.email_normalized == canonical_email))


def user_by_id(db: Session, user_id: int, *, lock: bool = False) -> User | None:
    statement = select(User).where(User.id == user_id)
    return db.scalar(statement.with_for_update() if lock else statement)


def session_by_digest(db: Session, token_hash: bytes) -> AuthSession | None:
    return db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))


def revoke_sessions(
    db: Session, user_id: int, now: datetime, session_id: int | None = None
) -> None:
    statement = update(AuthSession).where(
        AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)
    )
    if session_id is not None:
        statement = statement.where(AuthSession.id == session_id)
    db.execute(statement.values(revoked_at=now))


def audit(
    db: Session,
    event_type: str,
    request_id: str | None,
    *,
    actor: User | None = None,
    actor_kind: ActorKind = ActorKind.GUEST,
    target: User | None = None,
    outcome: Outcome = Outcome.SUCCESS,
    reason: str | None = None,
) -> None:
    db.add(
        AuditEvent(
            actor_user_id=actor.id if actor else None,
            actor_kind=ActorKind(actor.role.value) if actor else actor_kind,
            event_type=event_type,
            target_type="USER" if target else None,
            target_id=str(target.id) if target else None,
            request_id=request_id,
            outcome=outcome,
            metadata_json={"reason_code": reason} if reason else None,
        )
    )


def users_page(
    db: Session,
    cursor: int | None,
    limit: int,
    search: str | None,
    role: Role | None,
    status: AccountStatus | None,
) -> list[User]:
    statement = select(User)
    if cursor is not None:
        statement = statement.where(User.id < cursor)
    if search:
        statement = statement.where(
            User.email_normalized.startswith(search.casefold(), autoescape=True)
            | User.display_name.startswith(search, autoescape=True)
        )
    if role is not None:
        statement = statement.where(User.role == role)
    if status is not None:
        statement = statement.where(User.status == status)
    return list(db.scalars(statement.order_by(User.id.desc()).limit(limit + 1)))


def audit_page(
    db: Session, cursor: int | None, limit: int, event_type: str | None
) -> list[AuditEvent]:
    statement = select(AuditEvent)
    if cursor is not None:
        statement = statement.where(AuditEvent.id < cursor)
    if event_type:
        statement = statement.where(AuditEvent.event_type == event_type)
    return list(db.scalars(statement.order_by(AuditEvent.id.desc()).limit(limit + 1)))

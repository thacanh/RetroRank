from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import ceil

from sqlalchemy import select, update
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import Session

from app.db import sessions, utc_now
from app.errors import ApiError
from app.models import RateLimitBucket
from app.security import digest


@dataclass(frozen=True)
class Reservation:
    scope: str
    subject_hash: bytes
    start: datetime
    end: datetime
    maximum: int

    @property
    def key(self) -> tuple[str, bytes, datetime]:
        return self.scope, self.subject_hash, self.start


def reserve(rules: list[tuple[str, str, int, int]]) -> list[Reservation]:
    now = utc_now()
    epoch = int(now.replace(tzinfo=UTC).timestamp())
    reservations = []
    for scope, subject, window_seconds, maximum in sorted(rules):
        start = datetime.fromtimestamp(epoch - epoch % window_seconds, UTC).replace(tzinfo=None)
        end = start + timedelta(seconds=window_seconds)
        reservations.append(Reservation(scope, digest(scope, subject), start, end, maximum))

    with sessions().begin() as db:
        for entry in reservations:
            stmt = insert(RateLimitBucket).values(
                scope=entry.scope,
                subject_hash=entry.subject_hash,
                window_start=entry.start,
                count=1,
                expires_at=entry.end,
            )
            db.execute(stmt.on_duplicate_key_update(count=RateLimitBucket.count + 1))
            count = db.scalar(
                select(RateLimitBucket.count).where(
                    RateLimitBucket.scope == entry.scope,
                    RateLimitBucket.subject_hash == entry.subject_hash,
                    RateLimitBucket.window_start == entry.start,
                )
            )
            if count is not None and count > entry.maximum:
                remaining = max(1, ceil((entry.end - now).total_seconds()))
                raise ApiError(429, "RATE_LIMITED", "Vui lòng thử lại sau.", retry_after=remaining)
    return reservations


def release_success(db: Session, reservations: list[Reservation]) -> None:
    for entry in reservations:
        db.execute(
            update(RateLimitBucket)
            .where(
                RateLimitBucket.scope == entry.scope,
                RateLimitBucket.subject_hash == entry.subject_hash,
                RateLimitBucket.window_start == entry.start,
                RateLimitBucket.count > 0,
            )
            .values(count=RateLimitBucket.count - 1)
        )

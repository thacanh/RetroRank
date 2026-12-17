import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from math import isfinite
from typing import Literal
from uuid import uuid4

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.cache.tables import generator_caches as caches
from app.cache.tables import generator_candidates as candidates
from app.cache.tables import history
from app.config import settings
from app.db import engine, utc_now
from app.live_targets import (
    AUGMENTED_CHECKPOINT_SHA256,
    BASELINE_CHECKPOINT_SHA256,
    GENERATOR_VERSION,
    MODEL_SHA256,
    PREPROCESSING_VERSION,
    RERANK_BUNDLE,
    RERANK_SEED,
    RERANK_VERSION,
    SEARCH_CONFIG,
    TEMPLATES_SHA256,
)

Outcome = Literal["CACHE_HIT", "CACHE_MISS"]
State = Literal["COMPLETED", "CLAIMED", "BUSY"]


@dataclass(frozen=True)
class Claim:
    cache_id: int
    token: str
    attempt: int


@dataclass(frozen=True)
class GeneratedCandidate:
    precursors: list[str]
    policy_score: float
    baseline_rank: int
    baseline_score: float
    augmented_rank: int
    augmented_score: float


@dataclass(frozen=True)
class Generated:
    product_smiles: str
    molecular_formula: str | None
    candidates: list[GeneratedCandidate]
    generator_ms: float
    rerank_ms: float


@dataclass(frozen=True)
class CachedCandidate:
    generator_rank: int
    precursors: list[str]
    policy_score: float
    baseline_rank: int | None
    baseline_score: float | None
    augmented_rank: int | None
    augmented_score: float | None


@dataclass(frozen=True)
class CachedGeneration:
    cache_id: int
    cache_key: str
    canonical_smiles: str
    molecular_formula: str | None
    generator_version: str
    preprocessing_version: str
    rerank_version: str | None
    rerank_bundle: str | None
    rerank_seed: int | None
    model_sha256: str
    templates_sha256: str
    baseline_checkpoint_sha256: str | None
    augmented_checkpoint_sha256: str | None
    search_config: dict
    candidate_hash: str
    generator_ms: float | None
    rerank_ms: float | None
    created_at: datetime
    completed_at: datetime
    candidates: list[CachedCandidate]


def generator_key(canonical: str) -> str:
    # K_G = SHA256(S || V_G || C_G || V_P || V_R), gom ca hash model, template va checkpoint rerank.
    payload = json.dumps(
        {
            "smiles": canonical,
            "generator": [GENERATOR_VERSION, MODEL_SHA256, TEMPLATES_SHA256],
            "rerank": [
                RERANK_VERSION,
                RERANK_BUNDLE,
                RERANK_SEED,
                BASELINE_CHECKPOINT_SHA256,
                AUGMENTED_CHECKPOINT_SHA256,
            ],
            "config": SEARCH_CONFIG,
            "preprocessing": PREPROCESSING_VERSION,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha256(payload.encode()).hexdigest()


def candidate_hash(items: list[GeneratedCandidate] | list[tuple[list[str], float]]) -> str:
    rows = []
    for item in items:
        if isinstance(item, GeneratedCandidate):
            rows.append(
                [
                    ".".join(item.precursors),
                    repr(float(item.policy_score)),
                    item.baseline_rank,
                    repr(float(item.baseline_score)),
                    item.augmented_rank,
                    repr(float(item.augmented_score)),
                ]
            )
        else:
            precursors, score = item
            rows.append([".".join(precursors), repr(float(score))])
    payload = json.dumps(rows, separators=(",", ":"))
    return sha256(payload.encode()).hexdigest()


def _locked(db, key: str):
    return (
        db.execute(
            select(caches.c.id, caches.c.status, caches.c.lease_expires_at, caches.c.attempts)
            .where(caches.c.cache_key == key)
            .with_for_update()
        )
        .mappings()
        .first()
    )


def acquire(canonical: str, key: str) -> tuple[State, int, Claim | None]:
    lease = timedelta(seconds=settings().generator_lease_seconds)
    with engine().begin() as db:
        now = utc_now()
        row = _locked(db, key)
        if row is None:
            token = str(uuid4())
            try:
                with db.begin_nested():
                    cache_id = db.execute(
                        insert(caches).values(
                            cache_key=key,
                            canonical_smiles=canonical,
                            canonical_sha256=sha256(canonical.encode()).digest(),
                            generator_version=GENERATOR_VERSION,
                            model_sha256=MODEL_SHA256,
                            templates_sha256=TEMPLATES_SHA256,
                            search_config=SEARCH_CONFIG,
                            preprocessing_version=PREPROCESSING_VERSION,
                            rerank_version=RERANK_VERSION,
                            rerank_bundle=RERANK_BUNDLE,
                            rerank_seed=RERANK_SEED,
                            baseline_checkpoint_sha256=BASELINE_CHECKPOINT_SHA256,
                            augmented_checkpoint_sha256=AUGMENTED_CHECKPOINT_SHA256,
                            status="RUNNING",
                            lease_token=token,
                            lease_expires_at=now + lease,
                            attempts=1,
                        )
                    ).inserted_primary_key[0]
                return "CLAIMED", cache_id, Claim(cache_id, token, 1)
            except IntegrityError:
                # Request khac vua tao cung cache key, doc lai ban ghi da commit.
                row = _locked(db, key)
                if row is None:
                    raise
        if row["status"] == "COMPLETED":
            return "COMPLETED", row["id"], None
        if row["status"] == "RUNNING" and row["lease_expires_at"] > now:
            return "BUSY", row["id"], None
        # Lease het han (tien trinh chet) hoac lan truoc FAILED: claim lai.
        token = str(uuid4())
        attempt = min(row["attempts"] + 1, 255)
        db.execute(
            update(caches)
            .where(caches.c.id == row["id"])
            .values(
                status="RUNNING",
                lease_token=token,
                lease_expires_at=now + lease,
                attempts=attempt,
                error_code=None,
            )
        )
        return "CLAIMED", row["id"], Claim(row["id"], token, attempt)


def _owned(db, claim: Claim):
    row = (
        db.execute(
            select(caches.c.status, caches.c.lease_token)
            .where(caches.c.id == claim.cache_id)
            .with_for_update()
        )
        .mappings()
        .first()
    )
    return bool(row and row["status"] == "RUNNING" and row["lease_token"] == claim.token)


def publish(claim: Claim, result: Generated) -> bool:
    items = result.candidates
    max_candidates = SEARCH_CONFIG["max_candidates"]
    expected_ranks = set(range(1, len(items) + 1))
    if (
        len(items) > max_candidates
        or any(
            not item.precursors
            or not isfinite(item.policy_score)
            or item.policy_score <= 0
            or not isfinite(item.baseline_score)
            or not isfinite(item.augmented_score)
            for item in items
        )
        or {item.baseline_rank for item in items} != expected_ranks
        or {item.augmented_rank for item in items} != expected_ranks
    ):
        raise ValueError("INVALID_GENERATOR_OUTPUT")
    with engine().begin() as db:
        # Fencing token: chi tien trinh dang giu lease moi duoc cong bo ket qua.
        if not _owned(db, claim):
            return False
        if items:
            db.execute(
                insert(candidates),
                [
                    dict(
                        cache_id=claim.cache_id,
                        generator_rank=rank,
                        precursor_smiles=".".join(item.precursors),
                        precursor_count=len(item.precursors),
                        policy_score=float(item.policy_score),
                        baseline_rank=item.baseline_rank,
                        baseline_score=float(item.baseline_score),
                        augmented_rank=item.augmented_rank,
                        augmented_score=float(item.augmented_score),
                    )
                    for rank, item in enumerate(items, start=1)
                ],
            )
        db.execute(
            update(caches)
            .where(caches.c.id == claim.cache_id)
            .values(
                status="COMPLETED",
                product_smiles=result.product_smiles,
                molecular_formula=result.molecular_formula,
                candidate_count=len(items),
                candidate_hash=candidate_hash(items),
                generator_ms=result.generator_ms,
                rerank_ms=result.rerank_ms,
                completed_at=utc_now(),
                lease_token=None,
                lease_expires_at=None,
                error_code=None,
            )
        )
        return True


def fail(claim: Claim, code: str) -> None:
    with engine().begin() as db:
        if not _owned(db, claim):
            return
        db.execute(
            update(caches)
            .where(caches.c.id == claim.cache_id)
            .values(status="FAILED", error_code=code[:60], lease_token=None, lease_expires_at=None)
        )


def read_completed(cache_id: int) -> CachedGeneration:
    with engine().connect() as db:
        row = (
            db.execute(
                select(caches).where(caches.c.id == cache_id, caches.c.status == "COMPLETED")
            )
            .mappings()
            .one()
        )
        rows = (
            db.execute(
                select(candidates)
                .where(candidates.c.cache_id == cache_id)
                .order_by(candidates.c.generator_rank)
            )
            .mappings()
            .all()
        )
    items = [
        CachedCandidate(
            generator_rank=item["generator_rank"],
            precursors=item["precursor_smiles"].split("."),
            policy_score=item["policy_score"],
            baseline_rank=item["baseline_rank"],
            baseline_score=item["baseline_score"],
            augmented_rank=item["augmented_rank"],
            augmented_score=item["augmented_score"],
        )
        for item in rows
    ]
    if row["rerank_version"] is not None:
        if any(
            item.baseline_rank is None
            or item.baseline_score is None
            or item.augmented_rank is None
            or item.augmented_score is None
            for item in items
        ):
            raise ValueError("CACHE_INTEGRITY")
        stored: list[GeneratedCandidate] | list[tuple[list[str], float]] = [
            GeneratedCandidate(
                precursors=item.precursors,
                policy_score=item.policy_score,
                baseline_rank=item.baseline_rank,
                baseline_score=item.baseline_score,
                augmented_rank=item.augmented_rank,
                augmented_score=item.augmented_score,
            )
            for item in items
        ]
    else:
        stored = [(item.precursors, item.policy_score) for item in items]
    # Khong tra cache neu so dong hoac hash ung vien khong khop ban ghi da cong bo.
    if len(items) != row["candidate_count"] or candidate_hash(stored) != row["candidate_hash"]:
        raise ValueError("CACHE_INTEGRITY")
    return CachedGeneration(
        cache_id=row["id"],
        cache_key=row["cache_key"],
        canonical_smiles=row["canonical_smiles"],
        molecular_formula=row["molecular_formula"],
        generator_version=row["generator_version"],
        preprocessing_version=row["preprocessing_version"],
        rerank_version=row["rerank_version"],
        rerank_bundle=row["rerank_bundle"],
        rerank_seed=row["rerank_seed"],
        model_sha256=row["model_sha256"],
        templates_sha256=row["templates_sha256"],
        baseline_checkpoint_sha256=row["baseline_checkpoint_sha256"],
        augmented_checkpoint_sha256=row["augmented_checkpoint_sha256"],
        search_config=row["search_config"],
        candidate_hash=row["candidate_hash"],
        generator_ms=row["generator_ms"],
        rerank_ms=row["rerank_ms"],
        created_at=row["created_at"],
        completed_at=row["completed_at"],
        candidates=items,
    )


def record_history(
    user_id: int, cache_id: int, outcome: Outcome, name: str | None, latency_ms: float
) -> int:
    with engine().begin() as db:
        return db.execute(
            insert(history).values(
                user_id=user_id,
                cache_id=cache_id,
                cache_outcome=outcome,
                input_name=name,
                latency_ms=latency_ms,
            )
        ).inserted_primary_key[0]


def list_history(user_id: int, limit: int, before: int | None) -> list[dict]:
    query = (
        select(
            history.c.id,
            history.c.requested_at,
            history.c.input_name,
            history.c.cache_outcome,
            history.c.latency_ms,
            caches.c.canonical_smiles,
            caches.c.candidate_count,
            caches.c.generator_version,
        )
        .join(caches, caches.c.id == history.c.cache_id)
        .where(history.c.user_id == user_id)
        .order_by(history.c.id.desc())
        .limit(limit)
    )
    if before is not None:
        query = query.where(history.c.id < before)
    with engine().connect() as db:
        return [dict(row) for row in db.execute(query).mappings()]


def summary() -> dict:
    with engine().connect() as db:
        states = dict(
            db.execute(select(caches.c.status, func.count()).group_by(caches.c.status)).all()
        )
        outcomes = dict(
            db.execute(
                select(history.c.cache_outcome, func.count()).group_by(history.c.cache_outcome)
            ).all()
        )
        failures = (
            db.execute(
                select(
                    caches.c.id,
                    caches.c.canonical_smiles,
                    caches.c.error_code,
                    caches.c.attempts,
                    caches.c.updated_at,
                )
                .where(caches.c.status == "FAILED")
                .order_by(caches.c.updated_at.desc())
                .limit(10)
            )
            .mappings()
            .all()
        )
    return {"states": states, "outcomes": outcomes, "failures": [dict(row) for row in failures]}

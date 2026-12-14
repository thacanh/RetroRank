import json
import os
import signal
from pathlib import Path
from threading import Event, Thread
from time import perf_counter
from uuid import uuid4

import torch
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.benchmark import tables as b
from app.db import database_status, engine, utc_now
from app.jobs import queue, registry
from app.jobs import tables as t
from app.ml import contract as c
from app.ml.engine import Engine, score_matrix, verified_bytes

MARKER = Path("/tmp/rr-worker-heartbeat")


def log(event: str, **values) -> None:
    print(json.dumps({"event": event, "time": utc_now().isoformat() + "Z", **values}), flush=True)


def heartbeat(identifier: str, status: str, bundle: str | None, error=None):
    with engine().begin() as db:
        values = dict(
            status=status,
            bundle_hash=bundle,
            runtime=f"CPU Torch {torch.__version__}",
            heartbeat_at=utc_now(),
            error_code=error,
        )
        stmt = insert(t.workers).values(id=identifier, **values)
        db.execute(stmt.on_duplicate_key_update(**values))
    MARKER.touch()


def touch_lease(stop: Event, lease: queue.Lease, bundle: str):
    while not stop.wait(queue.HEARTBEAT_SECONDS):
        try:
            heartbeat(lease.worker, "BUSY", bundle)
            if not queue.renew(lease):
                return
        except SQLAlchemyError:
            log("HEARTBEAT_DB_UNAVAILABLE", job_id=lease.id)


def load_engine(root: Path):
    with engine().connect() as db:
        compatible = registry.model_summary(db, available_only=True)
    if not compatible:
        return None, None
    versions = {row["bundle_hash"] for row in compatible}
    c.require(len(versions) == 1, "MODEL_UNAVAILABLE")
    first = compatible[0]
    evidence = first["evidence"]
    c.require(torch.__version__ == evidence["runtime"]["torch"], "MODEL_UNAVAILABLE")
    bundle = c.fingerprint(
        [evidence["index_sha256"], evidence["features_sha256"], torch.__version__]
    )
    c.require(versions == {bundle}, "ARTIFACT_CHANGED")
    for row in compatible:
        arm = row["arm"]
        verified_bytes(root / f"{arm}.pt", c.CHECKPOINTS[arm], 16_384)
        verified_bytes(root / f"{arm}.npz", c.NORMALIZERS[arm], 4096)
    return Engine(root, evidence), bundle


def run_job(lease: queue.Lease, runner: Engine, bundle: str):
    started = perf_counter()
    heartbeat(lease.worker, "BUSY", bundle)
    stop = Event()
    pulse = Thread(target=touch_lease, args=(stop, lease, bundle), daemon=True)
    pulse.start()
    try:
        with engine().connect() as db:
            source = registry.input_source(db, lease.list_id)
            requested = (
                db.execute(
                    select(
                        t.bindings,
                        b.models.c.protocol_id,
                        b.models.c.seed,
                        t.compatibilities.c.status,
                        t.compatibilities.c.bundle_hash.label("active_bundle"),
                    )
                    .join(b.models, b.models.c.id == t.bindings.c.model_id)
                    .join(t.compatibilities, t.compatibilities.c.model_id == t.bindings.c.model_id)
                    .where(t.bindings.c.job_id == lease.id)
                    .order_by(t.bindings.c.arm)
                )
                .mappings()
                .all()
            )
            candidates = (
                db.execute(
                    select(b.candidates)
                    .where(
                        b.candidates.c.list_id == lease.list_id,
                    )
                    .order_by(b.candidates.c.prior_rank)
                )
                .mappings()
                .all()
            )
        c.require(
            source is not None
            and source["bundle_hash"] == bundle
            and 0 < len(requested) <= 2
            and all(
                row["status"] == "AVAILABLE"
                and row["active_bundle"] == row["bundle_hash"] == bundle
                and row["seed"] == c.SEED
                for row in requested
            ),
            "MODEL_UNAVAILABLE",
        )
        if not queue.stage(lease, "LOADING_FROZEN"):
            return
        loaded = {row["arm"]: runner.get_model(row["arm"]) for row in requested}
        if not queue.stage(lease, "LOADING_FEATURES"):
            return
        start_features = perf_counter()
        candidate_identity = [[item["reactants_smiles"], item["prior"]] for item in candidates]
        c.require(
            c.fingerprint(candidate_identity) == source["candidate_fingerprint"],
            "CANDIDATE_ALIGNMENT",
        )
        matrix = runner.get_features(
            source["source_reaction_id"], candidate_identity, source["canonical_smiles"]
        )
        feature_ms = round((perf_counter() - start_features) * 1000, 3)
        if not queue.stage(lease, "RANKING"):
            return
        scored = []
        for row in requested:
            arm = row["arm"]
            model, load_ms = loaded[arm]
            started_inference = perf_counter()
            scores, order = score_matrix(matrix, arm, model)
            inference_ms = round(1000 * (perf_counter() - started_inference), 3)
            scored.append((row, scores, order, load_ms, inference_ms))
        # Nhãn reference chỉ được đọc để đánh giá sau khi các model đã chấm điểm.
        with engine().connect() as db:
            frozen = (
                db.execute(
                    select(b.ranks).where(
                        b.ranks.c.list_id == lease.list_id,
                        b.ranks.c.protocol_id == requested[0]["protocol_id"],
                        b.ranks.c.seed == c.SEED,
                    )
                )
                .mappings()
                .one()
            )
        outputs = []
        for row, scores, order, load_ms, inference_ms in scored:
            results = [
                dict(prior_rank=candidates[i]["prior_rank"], rank=rank, score=float(scores[i]))
                for rank, i in enumerate(order, 1)
            ]
            ref = next(
                (
                    rank
                    for rank, i in enumerate(order, 1)
                    if candidates[i]["precursor_id"] == source["reference_set_id"]
                ),
                None,
            )
            expected_ref = frozen[row["arm"] + "_rank"]
            c.require(ref == expected_ref, "REFERENCE_RANK_CHANGED")
            outputs.append(
                dict(
                    model_id=row["model_id"],
                    reference_rank=ref,
                    frozen_reference_rank=expected_ref,
                    runtime_ms=inference_ms,
                    rankings=results,
                    timings={"load_ms": load_ms, "feature_ms": feature_ms},
                )
            )
        if not queue.stage(lease, "PERSISTING"):
            return
        start_publish = perf_counter()
        if queue.publish(lease, outputs):
            log(
                "JOB_SUCCEEDED",
                job_id=lease.id,
                attempt=lease.attempt,
                candidates=len(candidates),
                job_ms=round((perf_counter() - started) * 1000, 3),
                persistence_ms=round((perf_counter() - start_publish) * 1000, 3),
                arms=[
                    {
                        "model_id": item["model_id"],
                        "inference_ms": item["runtime_ms"],
                        **item["timings"],
                    }
                    for item in outputs
                ],
            )
    except c.VerificationError as exc:
        code = str(exc) if str(exc) in queue.ERROR_MESSAGES else "INFERENCE_FAILED"
        queue.fail(lease, code)
        log("JOB_FAILED", job_id=lease.id, error_code=code)
    except (FileNotFoundError, OSError):
        queue.fail(lease, "ARTIFACT_CHANGED")
        log("JOB_FAILED", job_id=lease.id, error_code="ARTIFACT_CHANGED")
    except OperationalError:
        log("JOB_DB_INTERRUPTED", job_id=lease.id)
    except (SQLAlchemyError, ValueError, RuntimeError, KeyError):
        queue.fail(lease, "INFERENCE_FAILED")
        log("JOB_FAILED", job_id=lease.id, error_code="INFERENCE_FAILED")
    finally:
        stop.set()
        pulse.join(timeout=4)


def main():
    start = perf_counter()
    torch.set_num_threads(1)
    identifier = str(uuid4())
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    runner = bundle = None
    root = Path(os.environ.get("CHECKPOINT_ROOT", "/checkpoints")) / c.BUNDLE
    last_heartbeat = float("-inf")
    database_status()
    log(
        "WORKER_STARTED", worker_id=identifier, startup_ms=round((perf_counter() - start) * 1000, 2)
    )
    while not stop.is_set():
        try:
            if perf_counter() - last_heartbeat >= 8:
                error = None
                if runner is None:
                    try:
                        loading = perf_counter()
                        runner, bundle = load_engine(root)
                        if runner:
                            log(
                                "WORKER_READY",
                                worker_id=identifier,
                                bundle_load_ms=round((perf_counter() - loading) * 1000, 3),
                            )
                    except (ValueError, OSError, KeyError):
                        error = "ARTIFACT_CHANGED"
                heartbeat(identifier, "IDLE" if runner else "UNAVAILABLE", bundle, error)
                last_heartbeat = perf_counter()
                reaped = queue.reap()
                if reaped:
                    log("LEASES_RECOVERED", count=reaped)
            if runner and bundle and (lease := queue.claim(identifier, bundle)):
                run_job(lease, runner, bundle)
                heartbeat(identifier, "IDLE", bundle)
                last_heartbeat = perf_counter()
                continue
            stop.wait(0.35 if runner else 2)
        except SQLAlchemyError:
            log("WORKER_DB_UNAVAILABLE", worker_id=identifier)
            stop.wait(2)
    try:
        heartbeat(identifier, "STOPPED", bundle)
    except SQLAlchemyError:
        log("WORKER_STOPPED_DB_UNAVAILABLE", worker_id=identifier)
    MARKER.unlink(missing_ok=True)
    log("WORKER_STOPPED", worker_id=identifier)


if __name__ == "__main__":
    main()

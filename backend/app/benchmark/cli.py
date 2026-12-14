import argparse
import json
import sys
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
from uuid import uuid4
from zipfile import BadZipFile

from sqlalchemy import insert, select, text, update
from sqlalchemy.exc import SQLAlchemyError

from app.benchmark import tables as t
from app.benchmark.importer import import_release
from app.benchmark.source import compact_paths
from app.benchmark.storage import ArtifactError, acquire, load_manifest
from app.db import database_status, engine, utc_now
from app.models import ActorKind, AuditEvent, Outcome

LOCK = "retrorank-research-import"


@contextmanager
def import_lock():
    with engine().connect() as connection:
        if connection.scalar(text("SELECT GET_LOCK(:name, 0)"), {"name": LOCK}) != 1:
            raise ArtifactError("IMPORT_IN_PROGRESS")
        try:
            yield
        finally:
            connection.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": LOCK})


def audit(connection, release_id, run_id, operation, outcome, status):
    connection.execute(
        insert(AuditEvent.__table__).values(
            actor_kind=ActorKind.CLI,
            event_type="BENCHMARK_IMPORT" if operation == "import" else "ARTIFACT_VERIFIED",
            target_type="RESEARCH_RELEASE",
            target_id=str(release_id),
            outcome=outcome,
            request_id=uuid4().hex,
            metadata_json={"run_id": str(run_id), "result": status},
        )
    )


def start_run(manifest, operation):
    with engine().begin() as db:
        row = (
            db.execute(
                select(t.releases).where(
                    t.releases.c.name == manifest.dataset, t.releases.c.version == manifest.release
                )
            )
            .mappings()
            .first()
        )
        if row and (
            row["manifest_sha256"] != manifest.sha256 or row["git_commit"] != manifest.git_commit
        ):
            raise ArtifactError("RELEASE_VERSION_CONFLICT")
        if row is None:
            result = db.execute(
                insert(t.releases).values(
                    name=manifest.dataset,
                    version=manifest.release,
                    doi=manifest.doi,
                    git_commit=manifest.git_commit,
                    manifest_sha256=manifest.sha256,
                    status="DISCOVERED",
                )
            )
            release = result.inserted_primary_key[0]
            db.execute(
                insert(t.artifacts),
                [
                    dict(
                        release_id=release,
                        code=asset.id,
                        category=asset.category,
                        filename=asset.filename,
                        source_url=asset.url,
                        size_bytes=asset.size_bytes,
                        checksum_algorithm="SHA-256",
                        expected_checksum=asset.sha256,
                        license=asset.license,
                        verification_status="DISCOVERED",
                        import_status="NOT_IMPORTED",
                    )
                    for asset in manifest.assets
                ],
            )
        else:
            release = row["id"]
        db.execute(
            update(t.import_runs)
            .where(
                t.import_runs.c.release_id == release,
                t.import_runs.c.status == "RUNNING",
            )
            .values(status="FAILED", finished_at=utc_now(), error_code="INTERRUPTED")
        )
        db.execute(
            update(t.artifacts)
            .where(
                t.artifacts.c.release_id == release,
                t.artifacts.c.verification_status == "ACQUIRING",
            )
            .values(verification_status="FAILED", error_code="INTERRUPTED")
        )
        run = db.execute(
            insert(t.import_runs).values(
                release_id=release,
                operation=operation,
                status="RUNNING",
            )
        ).inserted_primary_key[0]
        artifact_ids = dict(
            db.execute(
                select(t.artifacts.c.code, t.artifacts.c.id).where(
                    t.artifacts.c.release_id == release
                )
            ).all()
        )
        return release, run, artifact_ids, row


def record_asset(asset_id, **fields):
    with engine().begin() as db:
        db.execute(update(t.artifacts).where(t.artifacts.c.id == asset_id).values(**fields))


def mark_run(db, release, run, operation, status, started, counts=None, error=None):
    elapsed = round((perf_counter() - started) * 1000)
    db.execute(
        update(t.import_runs)
        .where(t.import_runs.c.id == run)
        .values(
            status=status,
            finished_at=utc_now(),
            duration_ms=elapsed,
            counts=counts,
            error_code=error,
        )
    )
    audit(
        db,
        release,
        run,
        operation,
        Outcome.FAILURE if status == "FAILED" else Outcome.SUCCESS,
        status,
    )
    return elapsed


def report(phase, **fields):
    print(json.dumps({"phase": phase, **fields}, ensure_ascii=False), flush=True)


def run_operation(args):
    manifest = load_manifest(args.version)
    database_status()
    started = perf_counter()
    with import_lock():
        release, run, artifact_ids, existing = start_run(manifest, args.operation)
        counts = {"read": 0, "valid": 0, "invalid": 0, "inserted": 0, "skipped": 0, "published": 0}
        try:
            caches = {}
            for asset in manifest.assets:
                if not asset.required:
                    continue
                asset_id = artifact_ids[asset.id]
                record_asset(asset_id, verification_status="ACQUIRING", error_code=None)
                verified = perf_counter()
                try:
                    cache, observed = acquire(asset, args.store, args.inbox, online=args.online)
                except ArtifactError as exc:
                    state = {"MISSING_ARTIFACT": "MISSING", "CHECKSUM_MISMATCH": "INVALID"}.get(
                        exc.code, "FAILED"
                    )
                    record_asset(
                        asset_id,
                        verification_status=state,
                        observed_checksum=exc.observed,
                        error_code=exc.code,
                        verified_at=None,
                    )
                    raise
                record_asset(
                    asset_id,
                    verification_status="VERIFIED",
                    observed_checksum=observed,
                    storage_key=asset.key,
                    verified_at=utc_now(),
                )
                caches[asset.id] = cache
                report(
                    "VERIFIED",
                    artifact=asset.id,
                    sha256=observed,
                    duration_ms=round((perf_counter() - verified) * 1000),
                )
            with engine().begin() as db:
                if args.operation == "verify":
                    status = "VERIFIED"
                    counts["valid"] = counts["read"] = len(caches)
                elif existing and existing["status"] == "PUBLISHED":
                    status = "SKIPPED"
                    counts["skipped"] = sum(
                        existing["counts"][key]
                        for key in (
                            "reactions",
                            "candidate_lists",
                            "candidate_entries",
                            "reference_ranking_records",
                            "metrics",
                            "model_metadata",
                        )
                    )
                else:
                    code_path, pred_path = compact_paths(caches)
                    import_started = perf_counter()

                    def progress(phase, stats):
                        report(phase, **stats)
                        for key, value in stats.items():
                            counts[key] = value

                    totals = import_release(
                        db, manifest, code_path, pred_path, release, artifact_ids, progress
                    )
                    touched = sum(
                        totals[k]
                        for k in (
                            "reactions",
                            "candidate_lists",
                            "candidate_entries",
                            "reference_ranking_records",
                            "metrics",
                            "model_metadata",
                        )
                    )
                    counts.update(
                        totals, read=touched, valid=touched, published=touched, inserted=touched
                    )
                    db.execute(
                        update(t.releases)
                        .where(t.releases.c.id == release)
                        .values(
                            counts=totals,
                            status="PUBLISHED",
                            published_at=utc_now(),
                        )
                    )
                    db.execute(
                        update(t.artifacts)
                        .where(t.artifacts.c.release_id == release, t.artifacts.c.code.in_(caches))
                        .values(import_status="IMPORTED")
                    )
                    counts["import_ms"] = round((perf_counter() - import_started) * 1000)
                    status = "PUBLISHED"
                elapsed = mark_run(db, release, run, args.operation, status, started, counts)
            report(status, duration_ms=elapsed, **counts)
        except (
            ArtifactError,
            OSError,
            ValueError,
            TypeError,
            KeyError,
            BadZipFile,
            SQLAlchemyError,
        ) as exc:
            error = exc.code if isinstance(exc, ArtifactError) else type(exc).__name__.upper()
            counts["invalid"] += 1
            counts["inserted"] = counts["published"] = 0
            with engine().begin() as db:
                mark_run(db, release, run, args.operation, "FAILED", started, counts, error)
            raise ArtifactError(error) from exc


def main():
    parser = argparse.ArgumentParser(description="RetroRank frozen research release management")
    parser.add_argument("operation", choices=["verify", "import"])
    parser.add_argument("--version", default="0.1.0")
    parser.add_argument("--store", type=Path, default=Path("/artifacts"))
    parser.add_argument("--inbox", type=Path, default=Path("/inbox"))
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    try:
        run_operation(args)
    except (ArtifactError, SQLAlchemyError, RuntimeError) as exc:
        report("FAILED", error=str(exc) if isinstance(exc, ArtifactError) else type(exc).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

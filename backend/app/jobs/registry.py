import argparse
import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.mysql import insert as mysql_insert

from app.benchmark import tables as b
from app.db import database_status, engine, utc_now
from app.jobs import tables as t
from app.ml import contract as c
from app.models import ActorKind, AuditEvent, Outcome

WORKER_MAX_AGE = timedelta(seconds=25)


def runtime(db, bundle_hash=None):
    query = select(t.workers.c.id).where(
        t.workers.c.status.in_(("IDLE", "BUSY")),
        t.workers.c.heartbeat_at >= utc_now() - WORKER_MAX_AGE,
    )
    if bundle_hash is not None:
        query = query.where(t.workers.c.bundle_hash == bundle_hash)
    return db.scalar(query.limit(1)) is not None


def model_summary(db, *, available_only=False, model_id=None):
    query = (
        select(
            b.models.c.id,
            b.models.c.arm,
            b.models.c.seed,
            b.models.c.source_protocol,
            b.releases.c.version,
            b.releases.c.id.label("release_id"),
            b.pools.c.code.label("pool"),
            b.protocols.c.code.label("protocol"),
            t.compatibilities.c.status,
            t.compatibilities.c.input_dim,
            t.compatibilities.c.checkpoint_sha256,
            t.compatibilities.c.normalizer_sha256,
            t.compatibilities.c.cache_sha256,
            t.compatibilities.c.bundle_hash,
            t.compatibilities.c.evidence,
            t.compatibilities.c.verified_at,
        )
        .select_from(b.models)
        .join(b.releases, b.releases.c.id == b.models.c.release_id)
        .join(b.pools, b.pools.c.id == b.models.c.pool_id)
        .join(b.protocols, b.protocols.c.id == b.models.c.protocol_id)
        .outerjoin(t.compatibilities, t.compatibilities.c.model_id == b.models.c.id)
        .where(b.releases.c.status == "PUBLISHED")
    )
    if available_only:
        query = query.where(t.compatibilities.c.status == "AVAILABLE")
    if model_id is not None:
        query = query.where(b.models.c.id == model_id)
    return db.execute(query.order_by(b.models.c.id).limit(400)).mappings().all()


def input_source(db, list_id):
    return (
        db.execute(
            select(
                b.lists.c.id,
                b.reactions.c.release_id,
                b.reactions.c.source_reaction_id,
                b.reactions.c.reference_set_id,
                b.molecules.c.canonical_smiles,
                b.pools.c.id.label("pool_id"),
                b.pools.c.code.label("pool"),
                t.inputs.c.bundle_hash,
                t.inputs.c.candidate_fingerprint,
            )
            .select_from(b.lists)
            .join(b.reactions, b.reactions.c.id == b.lists.c.reaction_id)
            .join(b.molecules, b.molecules.c.id == b.reactions.c.product_id)
            .join(b.pools, b.pools.c.id == b.lists.c.pool_id)
            .join(t.inputs, t.inputs.c.list_id == b.lists.c.id)
            .where(b.lists.c.id == list_id)
        )
        .mappings()
        .first()
    )


def register(root: Path):
    database_status()
    evidence = json.loads((root / "evidence.json").read_bytes())
    c.require(
        evidence["release"] == c.RELEASE
        and evidence["git_commit"] == c.COMMIT
        and evidence["runtime"]["platform"] == "Linux"
        and evidence["runtime"]["torch"] == c.TORCH_VERSION
        and evidence["seed"] == c.SEED
        and evidence["protocol"] == c.PROTOCOL
        and evidence["pool"] == c.POOL
        and evidence["portable_npz_sha256"] == c.CACHE_SHA
        and tuple(evidence["feature_names"]) == c.FEATURE_NAMES,
        "VERIFICATION_RUNTIME_OR_SCOPE",
    )
    for file, field, pinned in (
        ("index.json", "index_sha256", c.DERIVED_INDEX_SHA),
        ("features.npy", "features_sha256", c.DERIVED_FEATURES_SHA),
    ):
        c.require(c.digest_file(root / file) == evidence[field] == pinned, "DERIVED_BUNDLE_HASH")
    index = json.loads((root / "index.json").read_bytes())
    c.require(len(index) == evidence["compared_common_covered"] and index, "VERIFIED_INPUTS_COUNT")
    bundle = c.fingerprint(
        [evidence["index_sha256"], evidence["features_sha256"], evidence["runtime"]["torch"]]
    )
    summary = {
        k: v
        for k, v in evidence.items()
        if k not in ("compact_alignment_exclusions", "elapsed_seconds")
    }

    with engine().begin() as db:
        release = (
            db.execute(
                select(b.releases)
                .where(
                    b.releases.c.version == c.RELEASE,
                    b.releases.c.git_commit == c.COMMIT,
                    b.releases.c.status == "PUBLISHED",
                )
                .with_for_update()
            )
            .mappings()
            .one()
        )
        items = db.execute(
            select(
                b.lists.c.id,
                b.reactions.c.source_reaction_id,
                b.molecules.c.canonical_smiles,
                b.candidates.c.reactants_smiles,
                b.candidates.c.prior,
            )
            .select_from(b.lists)
            .join(b.reactions, b.reactions.c.id == b.lists.c.reaction_id)
            .join(b.molecules, b.molecules.c.id == b.reactions.c.product_id)
            .join(b.pools, b.pools.c.id == b.lists.c.pool_id)
            .join(b.candidates, b.candidates.c.list_id == b.lists.c.id)
            .where(b.lists.c.release_id == release["id"], b.pools.c.code == c.POOL)
            .order_by(b.lists.c.id, b.candidates.c.prior_rank)
        ).all()
        entries = {}
        for item in items:
            ref = str(item.source_reaction_id)
            if ref in index:
                record = entries.setdefault(ref, (item.id, item.canonical_smiles, []))
                record[2].append([item.reactants_smiles, item.prior])
        c.require(entries.keys() == index.keys(), "DB_INPUT_SCOPE")
        bindings = []
        for ref, (list_id, product, candidates) in entries.items():
            digest = c.fingerprint(candidates)
            c.require(
                product == index[ref]["product"] and digest == index[ref]["candidate_fingerprint"],
                "DB_CANDIDATE_ALIGNMENT",
            )
            bindings.append(dict(list_id=list_id, bundle_hash=bundle, candidate_fingerprint=digest))
        existing = db.execute(
            select(t.inputs.c.list_id, t.inputs.c.candidate_fingerprint, t.inputs.c.bundle_hash)
        ).all()
        old_bundles = {item.bundle_hash for item in existing}
        c.require(
            not existing
            or {(item.list_id, item.candidate_fingerprint) for item in existing}
            == {(item["list_id"], item["candidate_fingerprint"]) for item in bindings},
            "IMMUTABLE_INPUT_BINDING",
        )
        if not existing:
            db.execute(insert(t.inputs), bindings)
        elif old_bundles != {bundle}:
            c.require(
                not any(runtime(db, previous) for previous in old_bundles)
                and db.scalar(
                    select(func.count())
                    .select_from(t.jobs)
                    .where(t.jobs.c.status.in_(("QUEUED", "RUNNING")))
                )
                == 0,
                "DRAIN_REQUIRED_BEFORE_RUNTIME_CHANGE",
            )
            db.execute(
                update(t.inputs)
                .where(t.inputs.c.bundle_hash.in_(old_bundles))
                .values(bundle_hash=bundle)
            )
        artifacts = dict(
            db.execute(
                select(b.artifacts.c.code, b.artifacts.c.id).where(
                    b.artifacts.c.release_id == release["id"]
                )
            ).all()
        )
        for code in ("selected-models", "ranker-features"):
            asset = (
                db.execute(select(b.artifacts).where(b.artifacts.c.id == artifacts[code]))
                .mappings()
                .one()
            )
            c.require(
                evidence["archives"][code] == asset["expected_checksum"], "ARTIFACT_REGISTRY_HASH"
            )
            db.execute(
                update(b.artifacts)
                .where(b.artifacts.c.id == asset["id"])
                .values(
                    verification_status="VERIFIED",
                    observed_checksum=asset["expected_checksum"],
                    verified_at=utc_now(),
                )
            )
        available = []
        for arm, arm_evidence in evidence["arms"].items():
            c.require(
                arm in c.COLUMNS
                and tuple(arm_evidence["columns"]) == c.COLUMNS[arm]
                and arm_evidence["checkpoint_sha256"] == c.CHECKPOINTS[arm]
                and arm_evidence["normalizer_sha256"] == c.NORMALIZERS[arm]
                and c.digest_file(root / f"{arm}.pt") == c.CHECKPOINTS[arm]
                and c.digest_file(root / f"{arm}.npz") == c.NORMALIZERS[arm],
                "MODEL_REGISTRY_BINDING",
            )
            validated = (
                arm_evidence["pass"]
                and arm_evidence["matching_full_order"] == evidence["compared_own_covered"]
                and arm_evidence["matching_reference_rank"] == evidence["compared_own_covered"]
                and arm_evidence["repeatable"] == evidence["compared_own_covered"]
                and arm_evidence["matching_compact_reference"] == len(index)
                and arm_evidence["scores_outside_tolerance"] == 0
            )
            model_id = db.execute(
                select(b.models.c.id)
                .join(b.pools, b.pools.c.id == b.models.c.pool_id)
                .join(b.protocols, b.protocols.c.id == b.models.c.protocol_id)
                .where(
                    b.models.c.release_id == release["id"],
                    b.models.c.arm == arm,
                    b.models.c.seed == c.SEED,
                    b.models.c.source_protocol == c.SOURCE_PROTOCOL,
                    b.pools.c.code == c.POOL,
                    b.protocols.c.code == c.PROTOCOL,
                ),
            ).scalar_one()
            old_bundle = db.scalar(
                select(t.compatibilities.c.bundle_hash).where(
                    t.compatibilities.c.model_id == model_id
                )
            )
            c.require(
                old_bundle is None or old_bundle == bundle or old_bundle in old_bundles,
                "IMMUTABLE_MODEL_BINDING",
            )
            values = dict(
                status="AVAILABLE" if validated else "INCOMPATIBLE",
                input_dim=len(c.COLUMNS[arm]),
                checkpoint_sha256=c.CHECKPOINTS[arm],
                normalizer_sha256=c.NORMALIZERS[arm],
                cache_sha256=c.CACHE_SHA,
                bundle_hash=bundle,
                checkpoint_artifact_id=artifacts["selected-models"],
                cache_artifact_id=artifacts["ranker-features"],
                evidence=summary,
                verified_at=utc_now(),
            )
            statement = mysql_insert(t.compatibilities).values(model_id=model_id, **values)
            db.execute(statement.on_duplicate_key_update(**values))
            if validated:
                available.append(arm)
        c.require(bool(available), "NO_VERIFIED_MODEL")
        db.execute(
            insert(AuditEvent.__table__).values(
                actor_kind=ActorKind.CLI,
                event_type="MODEL_REGISTERED",
                target_type="RESEARCH_RELEASE",
                target_id=str(release["id"]),
                outcome=Outcome.SUCCESS,
                request_id=uuid4().hex,
                metadata_json={
                    "arms": available,
                    "verified_inputs": len(bindings),
                    "bundle_sha256": bundle,
                },
            )
        )
    print(
        json.dumps(
            {"available": available, "bundle_sha256": bundle, "verified_inputs": len(bindings)}
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    options = parser.parse_args()
    register(options.bundle)

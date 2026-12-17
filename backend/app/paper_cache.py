from csv import DictReader
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from io import StringIO
from json import loads
from pathlib import Path
from threading import Lock
from typing import Literal
from zipfile import BadZipFile, ZipFile

from pydantic import BaseModel, FiniteFloat, ValidationError

from app.benchmark.storage import ArtifactError, Asset, load_manifest, verify_file
from app.config import settings
from app.ml import contract

PRIMARY = "predictions_and_statistics/primary"
SEEDS = tuple(range(42, 62))
MAX_BYTES = 6_000_000
READ_LOCK = Lock()
ALT_RANKS = {
    "aizynthfinder_only": "39fb677d75dc97b11fff1647e41495359340233d8a647a6ae109ac6423fe72c9",
    "localretro_only": "2f8a26897f0db5fd92d793fba27a6dde131ea02b704095c17c58b79eb5a1d68e",
    "merged": "31da412347a144058d47aab49a2e216b2be1962eebaa3d0c2681ea624b6201c4",
}

# Định danh của ba chuỗi nguồn có dạng viết khác khi chuẩn hóa bằng RDKit 2025.09.6.
CANONICAL_ALIASES = {
    45204: (
        "f7eb473ec00a2dbd207a019b8cb89fe70cea748d965e5fd7886aedf1160f40c8",
        "85c79564ceba66aa583b372f4c7c86036dcef1e17bc279c0a41b2e064ff5c667",
    ),
    48457: (
        "2e69103f81fddad70c85db95964d3bd144277116d32a3dd16a11194595470c9c",
        "409f10aff3724240d3b5dff77b286a71fab68a577ce1abaceb99aae12f5cae8f",
    ),
    49374: (
        "f6bb3585700679afdc7f3cf09c75b2c84edb3de981680e40842ae9fb18caf801",
        "01cf26af44d6f63dcfc8cc6633f533c0913a157f986a1fabcd691d47fdc",
    ),
}

CacheState = Literal["AVAILABLE", "NOT_INSTALLED", "INVALID"]


class ArchivedCandidate(BaseModel):
    smiles: str
    prior_rank: int
    baseline_rank: int
    augmented_rank: int
    baseline_score: FiniteFloat
    augmented_score: FiniteFloat


class ArchivedPreview(BaseModel):
    reaction_id: int
    product_smiles: str | None


class ArchivedPoolRank(BaseModel):
    pool: str
    candidate_count: int
    covered: bool
    prior_rank: int | None
    baseline_rank: int | None
    augmented_rank: int | None


class ArchivedRanking(ArchivedPreview):
    seed: int
    protocol: str = contract.SOURCE_PROTOCOL
    release: str = contract.RELEASE
    reference: str | None = None
    prior_reference_rank: int | None = None
    baseline_reference_rank: int | None = None
    augmented_reference_rank: int | None = None
    member_sha256: dict[str, str]
    candidates: list[ArchivedCandidate]
    pool_ranks: list[ArchivedPoolRank]


@dataclass(frozen=True)
class PoolRecord:
    candidate_count: int
    prior_rank: int | None
    ranks: tuple[tuple[int | None, int | None], ...]


@dataclass(frozen=True)
class PaperIndex:
    by_id: dict[int, str]
    by_product: dict[str, tuple[int, ...]]
    pool_rows: dict[str, dict[int, PoolRecord]]


@lru_cache(maxsize=1)
def frozen_asset() -> Asset:
    return next(item for item in load_manifest(contract.RELEASE).assets if item.id == "frozen-results")


@lru_cache(maxsize=1)
def verified_archive(path: Path, size: int, modified: int) -> tuple[Path, int, int]:
    verify_file(path, frozen_asset())
    return path, size, modified


def read_member(archive: ZipFile, member: str, expected: str | None = None) -> tuple[bytes, str]:
    with archive.open(member) as stream:
        raw = stream.read(MAX_BYTES + 1)
    digest = sha256(raw).hexdigest()
    if len(raw) > MAX_BYTES or (expected and digest != expected):
        raise ArtifactError("FROZEN_MEMBER_CHECKSUM")
    return raw, digest


def read_predictions(archive: ZipFile, arm: str, seed: int) -> tuple[dict[int, dict[str, str]], str]:
    member = f"{PRIMARY}/historical/predictions/{arm}_seed_{seed}.csv"
    raw, digest = read_member(archive, member, contract.PREDICTIONS[arm] if seed == contract.SEED else None)
    rows = {}
    for row in DictReader(StringIO(raw.decode("utf-8"), newline="")):
        key = int(row["reaction_id"])
        if key in rows or row["source_split"] != "test":
            raise ArtifactError("FROZEN_PREDICTION_SCOPE")
        rows[key] = row
    if len(rows) != 3985:
        raise ArtifactError("FROZEN_PREDICTION_COUNT")
    return rows, digest


def arm_order(row: dict[str, str], original: list[str]) -> dict[str, tuple[int, float]]:
    ranked = loads(row["reranked_candidates_json"])
    if len(ranked) != len(original) or set(ranked) != set(original):
        raise ArtifactError("FROZEN_CANDIDATE_ALIGNMENT")
    return {item: (rank, score) for rank, (item, score) in enumerate(
        zip(ranked, loads(row["reranked_scores_json"]), strict=True), start=1
    )}


@lru_cache(maxsize=1)
def read_index(signature: tuple[Path, int, int]) -> PaperIndex:
    with ZipFile(signature[0]) as archive:
        historical, _ = read_predictions(archive, "augmented", contract.SEED)
        pool_rows = {}
        for pool, digest in ALT_RANKS.items():
            raw, _ = read_member(archive, f"{PRIMARY}/{pool}/reaction_ranks.jsonl", digest)
            records = {}
            for line in raw.splitlines():
                row = loads(line)
                reaction_id = row["reaction_id"]
                if reaction_id in records or row["source_split"] != "test" or row["pool_name"] != pool:
                    raise ArtifactError("FROZEN_POOL_SCOPE")
                ranks = tuple(
                    (row.get(f"baseline_rank_seed_{seed}"), row.get(f"augmented_rank_seed_{seed}"))
                    for seed in SEEDS
                ) if row["covered"] else ()
                records[reaction_id] = PoolRecord(row["candidate_count"], row["prior_rank"] or None, ranks)
            if len(records) != 5004 or not historical.keys() <= records.keys():
                raise ArtifactError("FROZEN_POOL_COHORT")
            if pool_rows and records.keys() != next(iter(pool_rows.values())).keys():
                raise ArtifactError("FROZEN_POOL_COHORT")
            pool_rows[pool] = records

    by_product = {}
    for reaction_id, row in historical.items():
        key = sha256(row["product_smiles"].encode()).hexdigest()
        by_product.setdefault(key, []).append(reaction_id)
        if alias := CANONICAL_ALIASES.get(reaction_id):
            if key != alias[0]:
                raise ArtifactError("FROZEN_ALIAS_CHECKSUM")
            by_product.setdefault(alias[1], []).append(reaction_id)
    return PaperIndex(
        {key: row["product_smiles"] for key, row in historical.items()},
        {key: tuple(ids) for key, ids in by_product.items()}, pool_rows,
    )


@lru_cache(maxsize=2)
def read_seed(signature: tuple[Path, int, int], seed: int) -> tuple[
    dict[int, dict[str, str]], dict[int, dict[str, str]], dict[str, str],
]:
    with ZipFile(signature[0]) as archive:
        baseline, baseline_sha = read_predictions(archive, "baseline", seed)
        augmented, augmented_sha = read_predictions(archive, "augmented", seed)
    if baseline.keys() != augmented.keys():
        raise ArtifactError("FROZEN_PREDICTION_ALIGNMENT")
    return baseline, augmented, {"baseline": baseline_sha, "augmented": augmented_sha}


def archive_snapshot() -> tuple[tuple[Path, int, int], PaperIndex]:
    path = settings().research_archive_root / frozen_asset().key
    stat = path.stat()
    with READ_LOCK:
        signature = verified_archive(path, stat.st_size, stat.st_mtime_ns)
        return signature, read_index(signature)


def comparison(snapshot: tuple[tuple[Path, int, int], PaperIndex], reaction_id: int, seed: int) -> ArchivedRanking:
    signature, index = snapshot
    if seed not in SEEDS or reaction_id not in index.pool_rows["merged"]:
        raise KeyError(reaction_id)
    pools = []
    for pool, records in index.pool_rows.items():
        row = records[reaction_id]
        baseline, augmented = row.ranks[seed - SEEDS[0]] if row.ranks else (None, None)
        pools.append(ArchivedPoolRank(
            pool=pool, candidate_count=row.candidate_count, covered=bool(row.ranks),
            prior_rank=row.prior_rank, baseline_rank=baseline, augmented_rank=augmented,
        ))
    if reaction_id not in index.by_id:
        return ArchivedRanking(reaction_id=reaction_id, product_smiles=None, seed=seed,
                               member_sha256=ALT_RANKS, candidates=[], pool_ranks=pools)
    with READ_LOCK:
        baseline_rows, augmented_rows, digests = read_seed(signature, seed)
    base, aug = baseline_rows[reaction_id], augmented_rows[reaction_id]
    if aug["product_smiles"] != index.by_id[reaction_id] or any(base[key] != aug[key] for key in (
        "product_smiles", "ground_truth", "baseline_candidates_json", "baseline_rank",
    )):
        raise ArtifactError("FROZEN_PRIOR_ALIGNMENT")
    original = loads(aug["baseline_candidates_json"])
    if not 1 <= len(original) == len(set(original)) == int(aug["candidate_count"]) <= 10:
        raise ArtifactError("FROZEN_PRIOR_COUNT")
    base_order, aug_order = arm_order(base, original), arm_order(aug, original)
    reference = aug["ground_truth"]
    prior_rank = int(aug["baseline_rank"])
    if original[prior_rank - 1] != reference or base_order[reference][0] != int(base["reranked_rank"]) or (
        aug_order[reference][0] != int(aug["reranked_rank"])
    ):
        raise ArtifactError("FROZEN_REFERENCE_ALIGNMENT")
    return ArchivedRanking(
        reaction_id=reaction_id, product_smiles=aug["product_smiles"], reference=reference, seed=seed,
        prior_reference_rank=prior_rank, baseline_reference_rank=base_order[reference][0],
        augmented_reference_rank=aug_order[reference][0], member_sha256={**digests, **ALT_RANKS},
        pool_ranks=pools,
        candidates=[ArchivedCandidate(
            smiles=item, prior_rank=rank, baseline_rank=base_order[item][0],
            augmented_rank=aug_order[item][0], baseline_score=base_order[item][1],
            augmented_score=aug_order[item][1],
        ) for rank, item in enumerate(original, start=1)],
    )


def find_rankings(canonical: str) -> tuple[CacheState, list[ArchivedRanking]]:
    try:
        snapshot = archive_snapshot()
        ids = snapshot[1].by_product.get(sha256(canonical.encode()).hexdigest(), ())
        return "AVAILABLE", [comparison(snapshot, reaction_id, contract.SEED) for reaction_id in ids[:20]]
    except FileNotFoundError:
        return "NOT_INSTALLED", []
    except (ArtifactError, BadZipFile, KeyError, IndexError, OSError, ValueError, ValidationError):
        return "INVALID", []

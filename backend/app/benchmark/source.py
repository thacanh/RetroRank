import csv
import hashlib
import io
import json
from collections.abc import Iterator
from math import isfinite
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from app.benchmark.storage import ArtifactError, Manifest

COMPACT = "code/data/common_test_3814/"
RANKING_MEMBER = COMPACT + "reference_ranks.csv"
POOLS = {
    "historical_cap10": (
        "historical",
        "Historical AiZynthFinder-derived",
        "Frozen generator prior, giá trị gốc",
    ),
    "aizynthfinder_only": (
        "anchored_aiz",
        "Anchored AiZynthFinder",
        "Prior chuẩn hóa theo thứ hạng trước cap-10",
    ),
    "localretro_only": (
        "localretro",
        "LocalRetro-only",
        "Prior chuẩn hóa theo thứ hạng trước cap-10",
    ),
    "merged": (
        "merged",
        "Merged Union",
        "Maximum source rank-normalized prior, tie theo canonical identity",
    ),
}
KEYS = ("top1", "top3", "top5", "top10", "mrr")
ARMS = ("prior", "baseline", "augmented")
SEEDS = tuple(range(42, 62))
PROTOCOLS = {
    "primary": (
        "Primary · Pool-specific refitting",
        "PRIMARY",
        [
            "cap10-tuned-20seed-v1",
            "dd-expanded-pool-cap10-d1-v1",
            "cap10-final-statistics-v1",
            "dd-candidate-pool-transfer-inference-v1",
            "dd-n5-crossed-transfer-inference-v1",
        ],
    ),
    "n2": ("N2 · Fixed-checkpoint cross-inference", "SECONDARY", ["dd-n2-cross-inference-v1"]),
    "n3": ("N3-S3 · Prior re-selection", "ADAPTATION", ["dd-n3-pool-specific-selection-v1"]),
    "s4": ("N3-S4 · Full-grid adaptation", "ADAPTATION", ["dd-n3-s4-validation-grid-v1"]),
    "n4": ("N4 · Morgan transfer", "SECONDARY", ["dd-n4-morgan-atom-transfer-v1"]),
}
REACTION_FIELDS = (
    "reaction_id",
    "source_split",
    "reaction_class",
    "product_smiles",
    "canonical_product",
    "reference_reactants_smiles",
    "canonical_reference_reactants",
)
RANK_FIELDS = (
    "reaction_id",
    "pool",
    "seed",
    "candidate_count",
    "prior_reference_rank",
    "baseline_reference_rank",
    "augmented_reference_rank",
)


def require(valid: bool, code: str) -> None:
    if not valid:
        raise ArtifactError(code)


def finite(value: Any) -> float:
    result = float(value)
    require(isfinite(result), "NON_FINITE_VALUE")
    return result


def sha(text: str) -> bytes:
    return hashlib.sha256(text.encode("utf-8")).digest()


def member_json(archive: ZipFile, name: str) -> dict:
    with archive.open(name) as file:
        data = json.load(file)
    require(isinstance(data, dict), "INVALID_MEMBER_SCHEMA")
    return data


def member_csv(archive: ZipFile, name: str, required: tuple[str, ...] = ()) -> Iterator[dict]:
    with (
        archive.open(name) as data,
        io.TextIOWrapper(data, encoding="utf-8-sig", newline="") as text,
    ):
        rows = csv.DictReader(text)
        require(all(key in (rows.fieldnames or ()) for key in required), "CSV_COLUMNS_MISSING")
        for row in rows:
            require(
                None not in row and all(value is not None for value in row.values()),
                "INVALID_CSV_ROW",
            )
            yield row


def member_jsonl(archive: ZipFile, name: str) -> Iterator[dict]:
    with archive.open(name) as file:
        for line in file:
            row = json.loads(line)
            require(isinstance(row, dict), "INVALID_JSONL_ROW")
            yield row


def verify_compact(code: ZipFile, manifest: Manifest) -> dict:
    identity = member_json(code, "code/release_manifest.json")
    require(identity["version"] == manifest.release, "EMBEDDED_VERSION_MISMATCH")
    compact = member_json(code, COMPACT + "manifest.json")
    require(
        compact["candidate_cap"] == manifest.compared_cap
        and set(compact["pools"]) == POOLS.keys()
        and tuple(compact["seeds"]) == SEEDS
        and compact["split"] == "test",
        "COMPACT_SCOPE_MISMATCH",
    )
    expected = {"reactions.csv", "candidate_pools.jsonl", "reference_ranks.csv"}
    require(compact["files"].keys() == expected, "COMPACT_FILES_MISMATCH")
    for name, file_info in compact["files"].items():
        member = COMPACT + name
        require(code.getinfo(member).file_size == file_info["size_bytes"], "MEMBER_SIZE_MISMATCH")
        with code.open(member) as data:
            require(
                hashlib.file_digest(data, "sha256").hexdigest() == file_info["sha256"],
                "MEMBER_CHECKSUM_MISMATCH",
            )
    return compact


def compact_paths(caches: dict[str, Path]) -> tuple[Path, Path]:
    return caches["research-code"], caches["frozen-results"]

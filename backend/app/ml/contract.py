import hashlib
import json
from pathlib import Path

RELEASE = "0.1.0"
COMMIT = "d7c671f442717d8b38f7c5592171c2a6f9b24e9c"
POOL = "historical"
PROTOCOL = "primary"
SOURCE_PROTOCOL = "cap10-tuned-20seed-v1"
SEED = 42
TORCH_VERSION = "2.15.0+cpu"
BUNDLE = "historical-primary-42"
FEATURE_NAMES = (
    "prior_or_log_prob",
    "morgan_similarity",
    "atom_set_similarity",
    "reaction_distance",
    "cosine_reaction_vec",
    "n_fragments",
    "heavy_atom_ratio",
)
COLUMNS = {"baseline": (0, 1, 5, 6), "augmented": tuple(range(7))}
DROPOUT = {"baseline": 0.0, "augmented": 0.1}
HISTORICAL = "ranker_features/primary/historical/official_3d_prior_schema1"
SOURCE_CACHE_SHA = "9b3bf77dd1d721fb7b32b44b0a1be9511cd62a110ed271da34357d5f0de9319e"
CACHE_SHA = "968845cb7a90773d60e8023ea9a8e6d38d5fa4bd0d8a6b4e34bdb1f0fe02e626"
STRUCTURE_SHA = "7a5f5da2fb933b653656ef95a532fe43366ec1b261b64948e785dbab8ede5fd9"
DERIVED_INDEX_SHA = "5cbd2a459047a957b88bf340e3a1b35463460e46b32ff1911d9e33b9fd0a339c"
DERIVED_FEATURES_SHA = "1a7f50a20eaa3615f39cd8d3b74cf00cbd03096e4a1bfdbfe90d35e1c8160a23"
MODEL_ROOT = "selected_models/primary/historical"
FREEZE_SHA = "68463f1b8d279c47ed5c267e610caf3dc501274f434701b8be5d4c4ace5c51c7"
CHECKPOINTS = {
    "baseline": "d8bd5cf1623c68a92048151f2c5be752e1e43c3e6839f96f2c0fe4a1c15f7e7a",
    "augmented": "a370bee3b71310d2259be96a210dfcf1819768d3f97764ba721affa91fb56308",
}
NORMALIZERS = {
    "baseline": "0a029810c3f6bfe297fb8a7ee35f8568cae3e0ffd95398d398c6a9437a3d19e4",
    "augmented": "7a67092f2f8d1a190ed93cc7f3c4b86b0743a29d6e090795a5a50b75ce79b051",
}
PREDICTIONS = {
    "baseline": "356e5a17424647e6fde75fa4a6150ac7725fbf78ed4f595fb9e0fe2a5b1cf423",
    "augmented": "3620641edde4477a92419c75cef536eb966709441dbce70b7424cb6da085e13b",
}


class VerificationError(ValueError):
    pass


def require(valid: bool, code: str) -> None:
    if not valid:
        raise VerificationError(code)


def digest_file(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def canonical_bytes(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def fingerprint(value) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def identity(smiles: str) -> str:
    return ".".join(sorted(smiles.split(".")))

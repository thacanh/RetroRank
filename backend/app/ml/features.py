import hashlib
import io
import json
from pathlib import Path

import numpy as np

from app.ml import contract as c


def verified_bytes(path: Path, expected: str, size_limit: int) -> bytes:
    with path.open("rb") as handle:
        raw = handle.read(size_limit + 1)
    c.require(
        len(raw) <= size_limit and hashlib.sha256(raw).hexdigest() == expected, "ARTIFACT_CHANGED"
    )
    return raw


def load_normalizer(root: Path, arm: str):
    normalizer = verified_bytes(root / f"{arm}.npz", c.NORMALIZERS[arm], 4096)
    with np.load(io.BytesIO(normalizer), allow_pickle=False) as source:
        c.require(set(source.files) == {"mean", "std", "clip_sigma"}, "NORMALIZER_SCHEMA")
        mean, std, clip = (source[key] for key in ("mean", "std", "clip_sigma"))
    width = len(c.COLUMNS[arm])
    c.require(
        mean.shape == std.shape == (width,)
        and mean.dtype == std.dtype == np.float32
        and np.isfinite(mean).all()
        and np.isfinite(std).all()
        and (std >= 1e-6).all()
        and clip.shape == (1,)
        and clip.item() == 5.0,
        "NORMALIZER_SCHEMA",
    )
    return mean, std


def normalize(matrix: np.ndarray, arm: str, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    c.require(
        matrix.ndim == 2
        and matrix.shape[1] == len(c.FEATURE_NAMES)
        and 1 <= len(matrix) <= 10
        and matrix.dtype == np.float32
        and np.isfinite(matrix).all(),
        "FEATURE_SCHEMA",
    )
    return np.clip((matrix[:, c.COLUMNS[arm]] - mean) / std, -5.0, 5.0)


class FeatureCache:
    def __init__(self, root: Path, index_hash: str, features_hash: str):
        index = verified_bytes(root / "index.json", index_hash, 16 * 1024**2)
        features = verified_bytes(root / "features.npy", features_hash, 4 * 1024**2)
        self.records = json.loads(index)
        self.features = np.load(io.BytesIO(features), allow_pickle=False)
        c.require(
            self.features.ndim == 2 and self.features.shape[1] == len(c.FEATURE_NAMES),
            "FEATURE_SCHEMA",
        )
        self.features.flags.writeable = False

    def get_features(self, identifier: int, candidates: list, product: str) -> np.ndarray:
        record = self.records.get(str(identifier))
        c.require(
            record is not None
            and record["product"] == product
            and record["candidate_fingerprint"] == c.fingerprint(candidates)
            and record["length"] == len(candidates)
            and 0 <= record["offset"] <= len(self.features) - record["length"],
            "CANDIDATE_ALIGNMENT",
        )
        offset, length = record["offset"], record["length"]
        return self.features[offset : offset + length]

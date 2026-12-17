from dataclasses import dataclass
from hashlib import file_digest
import io
from pathlib import Path
from time import perf_counter

import numpy as np
from rdkit import Chem, DataStructs
from rdkit.Chem import AllChem
import torch
from torch import nn

from unimol_encoder import UNIMOL_DICT_SHA256, UNIMOL_WEIGHTS_SHA256, UniMolEncoder

# Tham chieu co dinh toi goi checkpoint Historical Primary seed 42 da xac minh.
RERANK_BUNDLE = "historical-primary-42"
RERANK_SEED = 42
RERANK_VERSION = "historical-primary-42/unimol-v1-no-h/rerank-v1"

COLUMNS = {"baseline": (0, 1, 5, 6), "augmented": tuple(range(7))}
DROPOUT = {"baseline": 0.0, "augmented": 0.1}
CHECKPOINTS = {
    "baseline": "d8bd5cf1623c68a92048151f2c5be752e1e43c3e6839f96f2c0fe4a1c15f7e7a",
    "augmented": "a370bee3b71310d2259be96a210dfcf1819768d3f97764ba721affa91fb56308",
}
NORMALIZERS = {
    "baseline": "0a029810c3f6bfe297fb8a7ee35f8568cae3e0ffd95398d398c6a9437a3d19e4",
    "augmented": "7a67092f2f8d1a190ed93cc7f3c4b86b0743a29d6e090795a5a50b75ce79b051",
}


class _Ranker(nn.Module):
    def __init__(self, arm: str):
        super().__init__()
        layers: list[nn.Module] = [nn.Linear(len(COLUMNS[arm]), 128), nn.ReLU()]
        if dropout := DROPOUT[arm]:
            layers.append(nn.Dropout(dropout))
        self.net = nn.Sequential(*layers, nn.Linear(128, 1))

    def forward(self, matrix: torch.Tensor) -> torch.Tensor:
        return self.net(matrix).squeeze(-1)


def _verified_bytes(path: Path, expected_sha256: str, size_limit: int) -> bytes:
    with path.open("rb") as stream:
        raw = stream.read(size_limit + 1)
    if len(raw) > size_limit:
        raise RuntimeError(f"Asset exceeds size limit: {path.name}")
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != expected_sha256:
            raise RuntimeError(f"Invalid checkpoint/normalizer checksum: {path.name}")
    return raw


def _load_arm(bundle_dir: Path, arm: str) -> tuple[_Ranker, np.ndarray, np.ndarray]:
    ckpt_bytes = _verified_bytes(bundle_dir / f"{arm}.pt", CHECKPOINTS[arm], 16_384)
    norm_bytes = _verified_bytes(bundle_dir / f"{arm}.npz", NORMALIZERS[arm], 4096)
    with np.load(io.BytesIO(norm_bytes), allow_pickle=False) as source:
        mean = source["mean"].astype(np.float32)
        std = source["std"].astype(np.float32)
        clip = float(source["clip_sigma"].item())
    if mean.shape != (len(COLUMNS[arm]),) or std.shape != mean.shape or clip != 5.0:
        raise RuntimeError(f"Unexpected normalizer schema for {arm}")
    model = _Ranker(arm)
    state = torch.load(io.BytesIO(ckpt_bytes), map_location="cpu", weights_only=True)
    model.load_state_dict(state, strict=True)
    return model.eval(), mean, std


def _morgan_fp(mol: Chem.Mol):
    return AllChem.GetMorganFingerprintAsBitVect(mol, 2, nBits=2048)


def _unimol_pair_features(prod_atoms: np.ndarray, react_atoms: np.ndarray) -> tuple[float, float, float]:
    # C_ij la tich vo huong sau chuan hoa L2 (+ 1e-10); p = mean(u_i), r = mean(v_j), d = p - r.
    u = prod_atoms.astype(np.float64, copy=False)
    v = react_atoms.astype(np.float64, copy=False)
    u_norm = u / (np.linalg.norm(u, axis=1, keepdims=True) + 1e-10)
    v_norm = v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-10)
    sim = u_norm @ v_norm.T
    atom_set_similarity = 0.5 * (float(sim.max(axis=1).mean()) + float(sim.max(axis=0).mean()))

    p = u.mean(axis=0)
    r = v.mean(axis=0)
    d = p - r
    reaction_distance = float(np.linalg.norm(d))
    p_norm = float(np.linalg.norm(p))
    if p_norm <= 1e-10 or reaction_distance <= 1e-10:
        cosine_reaction_vec = 0.0
    else:
        cosine_reaction_vec = float(np.dot(p, d) / (p_norm * reaction_distance))
    return atom_set_similarity, reaction_distance, cosine_reaction_vec


@dataclass(frozen=True)
class CandidateRank:
    baseline_rank: int
    baseline_score: float
    augmented_rank: int
    augmented_score: float


@dataclass(frozen=True)
class RerankOutput:
    ranks: list[CandidateRank]
    rerank_ms: float


class LiveReranker:
    def __init__(self, checkpoint_root: Path, unimol_root: Path):
        bundle_dir = checkpoint_root / RERANK_BUNDLE
        self.arms = {arm: _load_arm(bundle_dir, arm) for arm in ("baseline", "augmented")}
        self.encoder = UniMolEncoder(unimol_root, seed=RERANK_SEED)

    def metadata(self) -> dict:
        return {
            "rerank_bundle": RERANK_BUNDLE,
            "rerank_seed": RERANK_SEED,
            "rerank_version": RERANK_VERSION,
            "baseline_checkpoint_sha256": CHECKPOINTS["baseline"],
            "augmented_checkpoint_sha256": CHECKPOINTS["augmented"],
            "unimol_weights_sha256": UNIMOL_WEIGHTS_SHA256,
            "unimol_dict_sha256": UNIMOL_DICT_SHA256,
        }

    def extract_features(
        self, product_smiles: str, candidates: list[tuple[list[str], float]]
    ) -> np.ndarray:
        prod_mol = Chem.MolFromSmiles(product_smiles)
        if prod_mol is None:
            raise ValueError("Invalid product SMILES for rerank")
        prod_fp = _morgan_fp(prod_mol)
        prod_heavy = max(prod_mol.GetNumHeavyAtoms(), 1)

        # Ghep toan bo san pham va cac thanh phan tien chat thanh mot batch Uni-Mol duy nhat.
        batch_smiles = [product_smiles]
        cand_slices: list[tuple[int, int]] = []
        for precursors, _ in candidates:
            start = len(batch_smiles)
            batch_smiles.extend(precursors)
            cand_slices.append((start, len(batch_smiles)))
        encoded = self.encoder.encode_batch(batch_smiles)
        prod_atoms = encoded[0]

        matrix = np.zeros((len(candidates), 7), dtype=np.float32)
        for row_idx, ((precursors, policy_score), (start, end)) in enumerate(
            zip(candidates, cand_slices, strict=True)
        ):
            react_smiles = ".".join(precursors)
            react_mol = Chem.MolFromSmiles(react_smiles)
            if react_mol is None:
                raise ValueError(f"Invalid precursor SMILES: {react_smiles}")
            morgan_sim = float(DataStructs.TanimotoSimilarity(prod_fp, _morgan_fp(react_mol)))
            n_fragments = float(len(precursors))
            heavy_ratio = float(react_mol.GetNumHeavyAtoms()) / float(prod_heavy)
            react_atoms = np.concatenate(encoded[start:end], axis=0)
            atom_sim, react_dist, cos_vec = _unimol_pair_features(prod_atoms, react_atoms)
            matrix[row_idx] = (
                float(policy_score),
                morgan_sim,
                atom_sim,
                react_dist,
                cos_vec,
                n_fragments,
                heavy_ratio,
            )
        return matrix

    def _score_arm(self, matrix: np.ndarray, arm: str) -> tuple[np.ndarray, list[int]]:
        model, mean, std = self.arms[arm]
        normalized = np.clip((matrix[:, COLUMNS[arm]] - mean) / std, -5.0, 5.0).astype(np.float32)
        with torch.inference_mode():
            scores = model(torch.from_numpy(normalized)).numpy().astype(np.float64)
        if not np.isfinite(scores).all():
            raise RuntimeError(f"Non-finite rerank score for {arm}")
        order = np.argsort(-scores, kind="stable")
        ranks = [0] * len(scores)
        for rank_pos, idx in enumerate(order, start=1):
            ranks[int(idx)] = rank_pos
        return scores, ranks

    def rerank(
        self, product_smiles: str, candidates: list[tuple[list[str], float]]
    ) -> RerankOutput:
        started = perf_counter()
        if not candidates:
            return RerankOutput(ranks=[], rerank_ms=0.0)
        matrix = self.extract_features(product_smiles, candidates)
        base_scores, base_ranks = self._score_arm(matrix, "baseline")
        aug_scores, aug_ranks = self._score_arm(matrix, "augmented")
        items = [
            CandidateRank(
                baseline_rank=base_ranks[i],
                baseline_score=float(base_scores[i]),
                augmented_rank=aug_ranks[i],
                augmented_score=float(aug_scores[i]),
            )
            for i in range(len(candidates))
        ]
        return RerankOutput(ranks=items, rerank_ms=round((perf_counter() - started) * 1000, 3))

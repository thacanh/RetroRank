import io
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from torch import nn

from app.ml import contract as c
from app.ml.features import FeatureCache, load_normalizer, normalize, verified_bytes


class Ranker(nn.Module):
    def __init__(self, arm: str):
        super().__init__()
        layers = [nn.Linear(len(c.COLUMNS[arm]), 128), nn.ReLU()]
        if dropout := c.DROPOUT[arm]:
            layers.append(nn.Dropout(dropout))
        self.net = nn.Sequential(*layers, nn.Linear(128, 1))

    def forward(self, matrix: torch.Tensor) -> torch.Tensor:
        return self.net(matrix).squeeze(-1)


def load_arm(root: Path, arm: str):
    checkpoint = verified_bytes(root / f"{arm}.pt", c.CHECKPOINTS[arm], 16_384)
    mean, std = load_normalizer(root, arm)
    model = Ranker(arm)
    expected = model.state_dict()
    state = torch.load(io.BytesIO(checkpoint), map_location="cpu", weights_only=True)
    c.require(isinstance(state, dict) and state.keys() == expected.keys(), "CHECKPOINT_KEYS")
    for key, tensor in state.items():
        c.require(
            type(tensor) is torch.Tensor
            and tensor.device.type == "cpu"
            and tensor.shape == expected[key].shape
            and tensor.dtype == torch.float32
            and tensor.layout == torch.strided
            and bool(torch.isfinite(tensor).all()),
            "CHECKPOINT_TENSOR",
        )
    model.load_state_dict(state, strict=True)
    return model.eval(), mean, std


def score_matrix(matrix: np.ndarray, arm: str, model) -> tuple[np.ndarray, np.ndarray]:
    network, mean, std = model
    normalized = normalize(matrix, arm, mean, std)
    with torch.inference_mode():
        scores = network(torch.from_numpy(normalized)).numpy()
    c.require(scores.shape == (len(matrix),) and np.isfinite(scores).all(), "NON_FINITE_SCORE")
    return scores, np.argsort(-scores, kind="stable")


class Engine(FeatureCache):
    def __init__(self, root: Path, expected: dict):
        super().__init__(root, expected["index_sha256"], expected["features_sha256"])
        self.root = root
        self.models = {}

    def get_model(self, arm: str):
        started = perf_counter()
        if arm not in self.models:
            self.models[arm] = load_arm(self.root, arm)
        return self.models[arm], round(1000 * (perf_counter() - started), 3)

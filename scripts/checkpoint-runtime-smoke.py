import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch

from app.ml import contract
from app.ml.engine import Engine, load_arm, score_matrix


def rejects(run, code):
    try:
        run()
    except (contract.VerificationError, FileNotFoundError) as error:
        assert code in str(error), error
    else:
        raise AssertionError(code)


torch.set_num_threads(1)
root = Path("/checkpoints") / contract.BUNDLE
evidence = json.loads((root / "evidence.json").read_bytes())
runner = Engine(root, evidence)
arm = "augmented"
model, _ = runner.get_model(arm)
sample = runner.features[:9].copy()
first, order = score_matrix(sample, arm, model)
repeat, repeat_order = score_matrix(sample, arm, model)
assert np.array_equal(first, repeat) and np.array_equal(order, repeat_order)


def nonfinite_output(rows):
    return torch.full((len(rows),), torch.nan, dtype=torch.float32)


def identical_output(rows):
    return torch.zeros(len(rows), dtype=torch.float32)


rejects(lambda: score_matrix(sample, arm, (nonfinite_output, *model[1:])), "NON_FINITE_SCORE")
_, same_order = score_matrix(sample, arm, (identical_output, *model[1:]))
assert np.array_equal(same_order, np.arange(len(sample)))
rejects(lambda: score_matrix(sample[:, :4], arm, model), "FEATURE_SCHEMA")
sample[0, 0] = np.nan
rejects(lambda: score_matrix(sample, arm, model), "FEATURE_SCHEMA")
rejects(lambda: runner.get_features(45033, [], "incompatible fixture"), "CANDIDATE_ALIGNMENT")
with TemporaryDirectory() as directory:
    stage = Path(directory)
    rejects(lambda: load_arm(stage, arm), "augmented.pt")
    (stage / "augmented.pt").write_bytes(b"verification fixture")
    rejects(lambda: load_arm(stage, arm), "ARTIFACT_CHANGED")
    shutil.copyfile(root / "augmented.pt", stage / "augmented.pt")
    (stage / "augmented.npz").write_bytes(b"verification fixture")
    rejects(lambda: load_arm(stage, arm), "ARTIFACT_CHANGED")
print("Checkpoint runtime: 9 checks passed")

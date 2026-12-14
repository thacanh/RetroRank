import json

import numpy as np
import pytest
from sqlalchemy import select

from app.benchmark import tables as b
from app.config import settings
from app.db import engine
from app.jobs import registry
from app.jobs.inspection import cached_features, cached_normalizer
from app.jobs.service import models
from app.ml import contract as c
from app.ml.alignment import inspect_alignment
from app.ml.features import normalize


@pytest.mark.parametrize(
    ("exported", "expected"),
    (
        ([["R1", 0.5], ["R2", 0.5]], set()),
        ([["R2", 0.5], ["R1", 0.5]], {"candidate_order", "reference_identity"}),
        ([["R1", 0.5], ["X", 0.5]], {"candidate_membership"}),
        ([["R1", 0.5], ["R1", 0.5]], {"candidate_membership", "ambiguous_duplicates"}),
    ),
)
def test_classify_exact_identity(exported, expected):
    cached = [["R1", 0.5], ["R2", 0.5]]
    ranks = {f"{arm}_reference_rank": "1" for arm in ("prior", "baseline", "augmented")}
    issue = inspect_alignment(
        "P",
        cached,
        {"canonical_product": "P"},
        exported,
        {"baseline_candidates_json": json.dumps(["R1", "R2"]), "baseline_rank": "1"},
        ranks,
    )
    assert set(issue["categories"] if issue else ()) == expected


@pytest.mark.integration
def test_frozen_cache_alignment_normalization_and_registry():
    assert settings().allow_test_db and settings().db_name == "retrorank_m1_test"
    candidates = []
    with engine().connect() as db:
        list_id = db.scalar(
            select(b.lists.c.id)
            .join(b.reactions, b.reactions.c.id == b.lists.c.reaction_id)
            .join(b.pools, b.pools.c.id == b.lists.c.pool_id)
            .where(b.reactions.c.source_reaction_id == 45033, b.pools.c.code == c.POOL)
        )
        record = registry.input_source(db, list_id)
        candidates = [
            list(row)
            for row in db.execute(
                select(b.candidates.c.reactants_smiles, b.candidates.c.prior)
                .where(b.candidates.c.list_id == list_id)
                .order_by(b.candidates.c.prior_rank)
            )
        ]
    root = settings().checkpoint_root / c.BUNDLE
    cache = cached_features(root)
    product = record["canonical_smiles"]
    raw = cache.get_features(45033, candidates, product)
    mean, std = cached_normalizer(root, "augmented")
    observed = normalize(raw, "augmented", mean, std)
    assert len(raw) == 9 and raw.shape == observed.shape
    assert np.array_equal(observed, np.clip((raw - mean) / std, -5, 5))
    assert np.array_equal(raw[:, 0], np.asarray([row[1] for row in candidates], dtype=np.float32))
    for reaction, rows in (
        (0, candidates),
        (45033, candidates[::-1]),
        (45033, [candidates[0]] * 9),
    ):
        with pytest.raises(c.VerificationError, match="CANDIDATE_ALIGNMENT"):
            cache.get_features(reaction, rows, product)
    reviewed = [item for item in models() if item.agreement]
    augmented, baseline = reviewed
    assert (
        augmented.arm == "augmented" and augmented.agreement.reactions > augmented.verified_inputs
    )
    assert (
        baseline.arm == "baseline"
        and baseline.status == "INCOMPATIBLE"
        and baseline.verified_inputs is None
    )

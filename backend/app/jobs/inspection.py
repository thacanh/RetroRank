from functools import lru_cache
from pathlib import Path

from app.config import settings
from app.errors import ApiError
from app.jobs.schemas import FeatureValue, FeatureView, ResultView, RunView
from app.ml import contract as c
from app.ml.features import FeatureCache, load_normalizer, normalize

DEFINITIONS = (
    "Prior Historical dạng raw, trước chuẩn hóa cho checkpoint Primary.",
    "Morgan Tanimoto giữa product và tập precursor (radius 2, 2.048 bit).",
    "Trung bình đối xứng của max cosine giữa hai tập embedding nguyên tử Uni-Mol.",
    "Chuẩn L2 của hiệu giữa hai vector embedding product và precursor đã mean-pool.",
    "Cosine giữa vector product đã mean-pool và vector hiệu product trừ precursor.",
    "Số cấu phần SMILES không rỗng trong tập precursor đã lưu.",
    "Tổng số nguyên tử nặng của precursor chia cho số nguyên tử nặng của product.",
)


@lru_cache(maxsize=1)
def cached_features(root: Path):
    return FeatureCache(root, c.DERIVED_INDEX_SHA, c.DERIVED_FEATURES_SHA)


@lru_cache(maxsize=len(c.COLUMNS))
def cached_normalizer(root: Path, arm: str):
    return load_normalizer(root, arm)


def feature_rows(result: ResultView, run: RunView) -> list[FeatureView]:
    arm, prov = run.arm, run.provenance
    torch_version = prov.get("runtime", {}).get("torch")
    bundle = c.fingerprint([c.DERIVED_INDEX_SHA, c.DERIVED_FEATURES_SHA, torch_version])
    if (
        result.benchmark is None
        or result.job.release != c.RELEASE
        or result.job.pool != c.POOL
        or result.job.configuration.seed != c.SEED
        or prov.get("source_protocol") != c.SOURCE_PROTOCOL
        or prov.get("git_commit") != c.COMMIT
        or prov.get("bundle_sha256") != bundle
        or prov.get("portable_cache_sha256") != c.CACHE_SHA
        or prov.get("normalizer_sha256") != c.NORMALIZERS[arm]
        or prov.get("checkpoint_sha256") != c.CHECKPOINTS[arm]
        or prov.get("feature_columns") != [c.FEATURE_NAMES[index] for index in c.COLUMNS[arm]]
    ):
        raise ApiError(
            409, "FEATURE_SCOPE_UNAVAILABLE", "Tác vụ này không có feature cache tương thích."
        )
    rows = sorted(run.rankings, key=lambda row: row.prior_rank)
    root = settings().checkpoint_root / c.BUNDLE
    try:
        c.require(
            [row.prior_rank for row in rows] == list(range(1, len(rows) + 1)), "CANDIDATE_ORDER"
        )
        matrix = cached_features(root).get_features(
            result.job.reaction_id,
            [[row.reactants_smiles, row.prior] for row in rows],
            result.benchmark.canonical_product,
        )
        normalized = normalize(matrix, arm, *cached_normalizer(root, arm))
    except (OSError, ValueError) as error:
        raise ApiError(
            503, "FEATURE_CACHE_UNAVAILABLE", "Feature cache chưa sẵn sàng để đối chiếu."
        ) from error
    return [
        FeatureView(
            feature_schema="historical-3d+prior-schema1",
            cache_sha256=c.CACHE_SHA,
            normalizer_sha256=c.NORMALIZERS[arm],
            model_id=run.model_id,
            arm=arm,
            prior_rank=row.prior_rank,
            features=[
                FeatureValue(
                    name=c.FEATURE_NAMES[col],
                    definition=DEFINITIONS[col],
                    raw=float(matrix[i, col]),
                    normalized=float(normalized[i, j]),
                )
                for j, col in enumerate(c.COLUMNS[arm])
            ],
        )
        for i, row in enumerate(rows)
    ]

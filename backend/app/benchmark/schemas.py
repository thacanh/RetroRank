from datetime import datetime

from pydantic import BaseModel


class ReleaseView(BaseModel):
    id: str
    name: str
    version: str
    doi: str
    git_commit: str
    manifest_sha256: str
    status: str
    counts: dict[str, int]
    published_at: datetime | None


class PoolView(BaseModel):
    code: str
    source_code: str
    label: str
    prior_semantics: str
    candidate_cap: int
    covered_reactions: int
    full_test_reactions: int
    coverage: float


class ProtocolView(BaseModel):
    code: str
    label: str
    kind: str
    source_codes: list[str]
    seeds: list[int]
    reaction_detail: bool


class CohortView(BaseModel):
    code: str
    label: str
    definition: str
    reactions: int | None


class Overview(BaseModel):
    release: ReleaseView
    pools: list[PoolView]
    protocols: list[ProtocolView]
    cohorts: list[CohortView]
    artifact_integrity: str
    reaction_detail_cohort: str


class Interval(BaseModel):
    low: float
    high: float
    method: str
    level: float


class Provenance(BaseModel):
    artifact_code: str
    artifact_sha256: str
    member: str
    locator: str


class MetricView(BaseModel):
    metric_key: str
    pool_code: str
    comparison_pool_code: str | None
    kind: str
    metric: str
    arm: str
    seed: int | None
    n_seeds: int
    n_reactions: int
    value: float
    unit: str
    ci: Interval | None
    source_kind: str
    provenance: Provenance


class Summary(BaseModel):
    release: ReleaseView
    protocol: ProtocolView
    cohort: CohortView
    metrics: list[MetricView]
    availability: str
    seed: int | None
    pool: str | None


class ReactionPreview(BaseModel):
    reaction_id: int
    product_smiles: str
    reaction_class: str | None


class CandidateView(BaseModel):
    prior_rank: int
    reactants_smiles: str
    prior: float
    source_aizynthfinder: bool | None
    source_localretro: bool | None


class ReferenceRanks(BaseModel):
    seed: int
    prior_rank: int
    baseline_rank: int
    augmented_rank: int


class PoolDetail(BaseModel):
    pool_code: str
    benchmark_list_id: str | None = None
    status: str
    covered: bool | None
    prior_semantics: str
    candidates: list[CandidateView]
    reference_ranks: ReferenceRanks | None
    ranking_availability: str


class ReactionDetail(ReactionPreview):
    canonical_product: str
    recorded_reference: str
    reference_identity: str
    split: str
    release: ReleaseView
    cohort: str
    protocol: str
    lists: list[PoolDetail]
    provenance: list[Provenance]


class ArtifactView(BaseModel):
    code: str
    category: str
    filename: str
    version: str
    doi: str
    git_commit: str
    size_bytes: int
    source_url: str
    license: str
    checksum_algorithm: str
    expected_checksum: str
    observed_checksum: str | None
    verification_status: str
    import_status: str
    verified_at: datetime | None
    error_code: str | None


class RunView(BaseModel):
    id: str
    version: str
    operation: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    counts: dict[str, int] | None
    error_code: str | None

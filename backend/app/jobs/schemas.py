from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Arm = Literal["baseline", "augmented"]
State = Literal["QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "CANCELLED"]


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["checkpoint"]
    benchmark_list_id: str = Field(pattern=r"^[1-9][0-9]{0,15}$")
    protocol_id: Literal["primary"]
    seed: int = Field(strict=True, ge=1, le=65535)
    arms: list[Arm] = Field(min_length=1, max_length=2)

    @field_validator("arms")
    @classmethod
    def unique_arms(cls, values: list[Arm]) -> list[Arm]:
        if len(set(values)) != len(values):
            raise ValueError("Model arms phải khác nhau.")
        return sorted(values)


class Agreement(BaseModel):
    cohort: Literal["historical_own_covered"]
    reactions: int
    full_order_matches: int
    reference_rank_matches: int
    scores: int
    scores_inside_tolerance: int
    score_tolerance: str
    verified_at: datetime


class ModelView(BaseModel):
    id: str
    release_id: str
    version: str
    arm: Arm
    seed: int
    pool: str
    protocol: str
    source_protocol: str
    status: str
    available: bool
    reason: str | None
    input_dim: int | None
    feature_columns: list[str]
    checkpoint_sha256: str | None
    normalizer_sha256: str | None
    cache_sha256: str | None
    verified_inputs: int | None
    family: str | None = None
    agreement: Agreement | None = None


class InputView(BaseModel):
    benchmark_list_id: str
    reaction_id: int
    candidate_count: int
    pool: str
    release_id: str
    release: str


class ProductLookup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    canonical_product: str = Field(min_length=1, max_length=1024, pattern=r"^[\x21-\x7e]+$")


class Capabilities(BaseModel):
    checkpoint_available: bool
    reason: str | None
    worker_status: str
    live_prediction_available: Literal[False] = False
    models: list[ModelView]


class JobView(BaseModel):
    id: str
    mode: Literal["checkpoint"]
    status: State
    stage: str | None
    attempts: int
    max_attempts: int
    cancel_requested: bool
    configuration: Submission
    reaction_id: int
    pool: str
    release: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error_code: str | None
    error_message: str | None


class EventView(BaseModel):
    id: str
    event: str
    attempt: int
    detail: dict | None
    created_at: datetime


class CandidateScore(BaseModel):
    prior_rank: int
    reactants_smiles: str
    prior: float
    rank: int
    score: float
    rank_change: int


class RunView(BaseModel):
    model_id: str
    arm: Arm
    reference_rank: int | None
    frozen_reference_rank: int | None
    runtime_ms: float
    created_at: datetime
    provenance: dict
    rankings: list[CandidateScore]


class ResultView(BaseModel):
    origin: Literal["CHECKPOINT_INFERENCE"] = "CHECKPOINT_INFERENCE"
    job: JobView
    runs: list[RunView]
    benchmark: "BenchmarkContext | None" = None


class BenchmarkContext(BaseModel):
    release_id: str
    product_smiles: str
    canonical_product: str
    reference_smiles: str
    prior_reference_rank: int | None = None
    baseline_reference_rank: int | None = None
    augmented_reference_rank: int | None = None


class FeatureValue(BaseModel):
    name: str
    definition: str
    raw: float
    normalized: float


class FeatureView(BaseModel):
    source: Literal["FROZEN_FEATURE_CACHE"] = "FROZEN_FEATURE_CACHE"
    feature_schema: str
    cache_sha256: str
    normalizer_sha256: str
    model_id: str
    arm: Arm
    prior_rank: int
    features: list[FeatureValue]


class WorkerView(BaseModel):
    id: str
    status: str
    runtime: str
    error_code: str | None
    started_at: datetime
    heartbeat_at: datetime


class AdminJobView(BaseModel):
    id: str
    status: State
    stage: str | None
    attempts: int
    cancel_requested: bool
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: float | None
    error_code: str | None
    recovery_events: int


class Monitor(BaseModel):
    counts: dict[str, int]
    items: list[AdminJobView]
    next_cursor: str | None

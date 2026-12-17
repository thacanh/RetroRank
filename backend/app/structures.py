import json
from datetime import datetime
from hashlib import sha256
from time import perf_counter, sleep
from typing import Literal
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, ValidationError
from sqlalchemy import select

from app.auth.dependencies import AdminUser, CsrfUser, CurrentUser
from app.auth.rate_limit import reserve
from app.benchmark import tables
from app.benchmark.storage import ArtifactError
from app.cache import service as cache
from app.config import settings
from app.db import sessions
from app.errors import ApiError
from app.jobs.schemas import ProductLookup
from app.live_targets import (
    AUGMENTED_CHECKPOINT_SHA256,
    BASELINE_CHECKPOINT_SHA256,
    CATALOG,
    GENERATOR_VERSION,
    MODEL_SHA256,
    RERANK_BUNDLE,
    RERANK_SEED,
    RERANK_VERSION,
    TEMPLATES_SHA256,
)
from app.paper_cache import (
    SEEDS,
    ArchivedPreview,
    ArchivedRanking,
    CacheState,
    archive_snapshot,
    comparison,
    find_rankings,
)

router = APIRouter(prefix="/structures", tags=["Structure and precursor lookup"])

LOCAL_NAMES = {
    "metyl axetat": "methyl-acetate",
    "etyl axetat": "ethyl-acetate",
    "propyl axetat": "propyl-acetate",
    "butyl axetat": "butyl-acetate",
}
PRECURSOR_NAMES = {
    "CC(=O)O": "Axit axetic",
    "CC(=O)OC(C)=O": "Anhydrit axetic",
    "CC(=O)Cl": "Axetyl clorua",
    "CC(=O)Br": "Axetyl bromua",
    "C=COC(C)=O": "Vinyl acetate",
    "CCC(=O)O": "Axit propionic",
    "CCCC(=O)O": "Axit butyric",
    "O=C(O)c1ccccc1": "Axit benzoic",
    "O=C(O)c1ccccc1O": "Axit salicylic",
    "Nc1ccc(O)cc1": "4-Aminophenol",
    "CO": "Methanol",
    "CCO": "Ethanol",
    "CCCO": "Propan-1-ol",
    "CCCCO": "Butan-1-ol",
    "C1=CCC1": "Cyclobutene",
    "OC1CCC1": "Cyclobutanol",
    "O=C1CCC1": "Cyclobutanone",
    "CC(C)O": "Propan-2-ol",
    "CCC(C)O": "Butan-2-ol",
    "O=CO": "Axit formic",
    "O": "Nước",
    "COC=O": "Methyl formate",
    "COC(C)=O": "Methyl acetate",
    "CCOC(C)=O": "Ethyl acetate",
    "CCC(=O)OC": "Methyl propanoate",
    "CCCC(=O)OC": "Methyl butyrate",
    "COC(=O)c1ccccc1": "Methyl benzoate",
    "CC(C)(C)O": "2-Methylpropan-2-ol",
    "CC(C)CO": "2-Methylpropan-1-ol",
    "CCOC(=O)CC": "Ethyl propanoate",
    "CCC(=O)OC(C)(C)C": "Tert-butyl propanoate",
    "CCCC(=O)OCC": "Ethyl butyrate",
}


class NameInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=160)


class Compound(BaseModel):
    name: str
    smiles: str
    source: Literal["LOCAL_CATALOG", "PUBCHEM"]
    cid: int | None = None


class FrozenSample(BaseModel):
    reaction_id: int
    release_id: str
    release: str


class Precursor(BaseModel):
    name: str
    smiles: str


class LiveCandidate(BaseModel):
    generator_rank: int
    precursors: list[Precursor]
    policy_score: FiniteFloat
    baseline_rank: int | None = None
    baseline_score: FiniteFloat | None = None
    augmented_rank: int | None = None
    augmented_score: FiniteFloat | None = None


class CacheInfo(BaseModel):
    outcome: Literal["CACHE_HIT", "CACHE_MISS"]
    cache_key: str
    generator_version: str
    preprocessing_version: str
    rerank_version: str | None = None
    templates_sha256: str
    search_config: dict
    candidate_hash: str
    created_at: datetime
    completed_at: datetime
    generator_ms: float | None
    rerank_ms: float | None = None
    latency_ms: float
    history_id: str


class StructureResult(BaseModel):
    source: Literal["BENCHMARK_REPLAY", "LIVE_MODEL", "MODEL_NO_CANDIDATE"]
    archive_status: CacheState
    samples: list[FrozenSample] = Field(default_factory=list)
    archived_rankings: list[ArchivedRanking] = Field(default_factory=list)
    live_candidates: list[LiveCandidate] = Field(default_factory=list)
    precursors: list[Precursor] = Field(default_factory=list)
    model_sha256: str | None = None
    rerank_bundle: str | None = None
    rerank_seed: int | None = None
    rerank_version: str | None = None
    baseline_checkpoint_sha256: str | None = None
    augmented_checkpoint_sha256: str | None = None
    rerank_ms: FiniteFloat | None = None
    policy_score: FiniteFloat | None = None
    molecular_formula: str | None = None
    cache: CacheInfo | None = None


class PredictionRequest(ProductLookup):
    input_name: str | None = Field(default=None, max_length=200)


class HistoryItem(BaseModel):
    id: str
    requested_at: datetime
    input_name: str | None
    canonical_smiles: str
    cache_outcome: Literal["CACHE_HIT", "CACHE_MISS"]
    latency_ms: float
    candidate_count: int
    generator_version: str


class HistoryPage(BaseModel):
    items: list[HistoryItem]
    next_before: str | None


class CacheFailure(BaseModel):
    id: str
    canonical_smiles: str
    error_code: str | None
    attempts: int
    updated_at: datetime


class CacheSummary(BaseModel):
    states: dict[str, int]
    outcomes: dict[str, int]
    failures: list[CacheFailure]


class ArchivedPage(BaseModel):
    total_reactions: int
    historical_reactions: int
    matching: int
    items: list[ArchivedPreview]


class ExpansionCandidate(BaseModel):
    precursors: list[str] = Field(min_length=1, max_length=12)
    policy_score: FiniteFloat = Field(gt=0.0)
    baseline_rank: int = Field(ge=1, le=10)
    baseline_score: FiniteFloat
    augmented_rank: int = Field(ge=1, le=10)
    augmented_score: FiniteFloat


class ExpansionResult(BaseModel):
    product_smiles: str = Field(min_length=1, max_length=1024)
    molecular_formula: str | None = Field(default=None, max_length=120)
    model_sha256: str
    templates_sha256: str
    generator_version: str
    rerank_bundle: str
    rerank_seed: int
    rerank_version: str
    baseline_checkpoint_sha256: str
    augmented_checkpoint_sha256: str
    rerank_ms: FiniteFloat = Field(ge=0.0)
    candidates: list[ExpansionCandidate] = Field(max_length=10)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def catalog() -> list[Compound]:
    return [
        Compound(name=item.name, smiles=item.smiles, source="LOCAL_CATALOG")
        for item in CATALOG.values()
    ]


def resolve_name(name: str) -> list[Compound]:
    normalized = " ".join(name.casefold().split())
    for key, target in CATALOG.items():
        if normalized in {target.name.casefold(), target.iupac} or LOCAL_NAMES.get(normalized) == key:
            return [Compound(name=target.name, smiles=target.smiles, source="LOCAL_CATALOG")]

    url = (
        "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/"
        f"{quote(name, safe='')}/property/SMILES,Title/JSON"
    )
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "RetroRank/1.0"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=5) as response:
            content = response.read(131073)
        if len(content) > 131072:
            raise ValueError("Oversized response")
        rows = json.loads(content)["PropertyTable"]["Properties"]
        if not isinstance(rows, list):
            raise ValueError("Unexpected response")
    except HTTPError as error:
        if error.code == 404:
            return []
        raise ApiError(503, "NAME_LOOKUP_UNAVAILABLE", "PubChem chưa phản hồi. Thử lại sau.") from error
    except (URLError, TimeoutError, ValueError, KeyError, TypeError) as error:
        raise ApiError(503, "NAME_LOOKUP_UNAVAILABLE", "Không đọc được dữ liệu từ PubChem.") from error

    return [
        Compound(name=row.get("Title") or name, smiles=row["SMILES"], cid=row["CID"], source="PUBCHEM")
        for row in rows[:12]
        if isinstance(row, dict)
        and isinstance(row.get("SMILES"), str)
        and 0 < len(row["SMILES"]) <= 1024
        and isinstance(row.get("CID"), int)
    ]


def precursor_label(smiles: str, position: int) -> str:
    return PRECURSOR_NAMES.get(smiles, f"Tiền chất {position}")


def request_expansion(smiles: str) -> ExpansionResult:
    base_url = settings().live_model_url.rstrip("/")
    body = json.dumps({"smiles": smiles}).encode()
    request = Request(
        f"{base_url}/v1/expand",
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=30) as reply:
            raw = reply.read(65537)
        if len(raw) > 65536:
            raise ValueError("Oversized model response")
        result = ExpansionResult.model_validate_json(raw)
        identities = [tuple(sorted(item.precursors)) for item in result.candidates]
        expected_ranks = set(range(1, len(result.candidates) + 1))
        # Runtime phai dung phien ban bo sinh va checkpoint rerank da dua vao cache key.
        if (
            result.model_sha256 != MODEL_SHA256
            or result.templates_sha256 != TEMPLATES_SHA256
            or result.generator_version != GENERATOR_VERSION
            or result.rerank_bundle != RERANK_BUNDLE
            or result.rerank_seed != RERANK_SEED
            or result.rerank_version != RERANK_VERSION
            or result.baseline_checkpoint_sha256 != BASELINE_CHECKPOINT_SHA256
            or result.augmented_checkpoint_sha256 != AUGMENTED_CHECKPOINT_SHA256
            or len(set(identities)) != len(identities)
            or {item.baseline_rank for item in result.candidates} != expected_ranks
            or {item.augmented_rank for item in result.candidates} != expected_ranks
        ):
            raise ValueError("Unexpected model output")
    except HTTPError as error:
        if error.code == 422:
            raise ApiError(422, "INVALID_SMILES", "Cấu trúc SMILES không hợp lệ.") from error
        raise ApiError(503, "LIVE_MODEL_UNAVAILABLE", "Model AiZynthFinder chưa sẵn sàng.") from error
    except (URLError, TimeoutError, OSError, ValueError, ValidationError) as error:
        raise ApiError(503, "LIVE_MODEL_UNAVAILABLE", "Model AiZynthFinder chưa sẵn sàng.") from error
    return result


def generate(claim: cache.Claim, canonical: str) -> bool:
    started = perf_counter()
    try:
        result = request_expansion(canonical)
    except ApiError as error:
        cache.fail(claim, error.code)
        raise
    except Exception:
        cache.fail(claim, "GENERATOR_FAILED")
        raise
    generated = cache.Generated(
        product_smiles=result.product_smiles,
        molecular_formula=result.molecular_formula,
        candidates=[
            cache.GeneratedCandidate(
                precursors=item.precursors,
                policy_score=item.policy_score,
                baseline_rank=item.baseline_rank,
                baseline_score=item.baseline_score,
                augmented_rank=item.augmented_rank,
                augmented_score=item.augmented_score,
            )
            for item in result.candidates
        ],
        generator_ms=round((perf_counter() - started) * 1000, 3),
        rerank_ms=float(result.rerank_ms),
    )
    try:
        return cache.publish(claim, generated)
    except ValueError as error:
        cache.fail(claim, "INVALID_GENERATOR_OUTPUT")
        raise ApiError(503, "LIVE_MODEL_UNAVAILABLE", "Model AiZynthFinder trả kết quả không hợp lệ.") from error


def cached_generation(canonical: str) -> tuple[int, cache.Outcome]:
    key = cache.generator_key(canonical)
    deadline = perf_counter() + settings().generator_wait_seconds
    while True:
        state, cache_id, claim = cache.acquire(canonical, key)
        if state == "COMPLETED":
            return cache_id, "CACHE_HIT"
        if claim is not None:
            if generate(claim, canonical):
                return cache_id, "CACHE_MISS"
            continue
        # Request khac dang giu lease cho cung cache key, doi ket qua thay vi goi lai bo sinh.
        if perf_counter() >= deadline:
            raise ApiError(
                503, "GENERATOR_BUSY", "Cấu trúc này đang được dự đoán. Thử lại sau ít phút.", 5
            )
        sleep(0.2)


def live_result(
    stored: cache.CachedGeneration,
    archive_status: CacheState,
    outcome: cache.Outcome,
    latency_ms: float,
    history_id: int,
) -> StructureResult:
    candidates = [
        LiveCandidate(
            generator_rank=item.generator_rank,
            precursors=[
                Precursor(name=precursor_label(smiles, index), smiles=smiles)
                for index, smiles in enumerate(item.precursors, start=1)
            ],
            policy_score=item.policy_score,
            baseline_rank=item.baseline_rank,
            baseline_score=item.baseline_score,
            augmented_rank=item.augmented_rank,
            augmented_score=item.augmented_score,
        )
        for item in stored.candidates
    ]
    first = candidates[0] if candidates else None
    return StructureResult(
        source="LIVE_MODEL" if candidates else "MODEL_NO_CANDIDATE",
        archive_status=archive_status,
        model_sha256=stored.model_sha256,
        rerank_bundle=stored.rerank_bundle,
        rerank_seed=stored.rerank_seed,
        rerank_version=stored.rerank_version,
        baseline_checkpoint_sha256=stored.baseline_checkpoint_sha256,
        augmented_checkpoint_sha256=stored.augmented_checkpoint_sha256,
        rerank_ms=stored.rerank_ms,
        live_candidates=candidates,
        policy_score=first.policy_score if first else None,
        precursors=first.precursors if first else [],
        molecular_formula=stored.molecular_formula,
        cache=CacheInfo(
            outcome=outcome,
            cache_key=stored.cache_key,
            generator_version=stored.generator_version,
            preprocessing_version=stored.preprocessing_version,
            rerank_version=stored.rerank_version,
            templates_sha256=stored.templates_sha256,
            search_config=stored.search_config,
            candidate_hash=stored.candidate_hash,
            created_at=stored.created_at,
            completed_at=stored.completed_at,
            generator_ms=stored.generator_ms,
            rerank_ms=stored.rerank_ms,
            latency_ms=latency_ms,
            history_id=str(history_id),
        ),
    )


def predict_structure(
    canonical: str, user_id: int | None = None, input_name: str | None = None
) -> StructureResult:
    started = perf_counter()
    statement = (
        select(
            tables.reactions.c.source_reaction_id.label("reaction_id"),
            tables.releases.c.id.label("release_id"),
            tables.releases.c.version.label("release"),
        )
        .select_from(tables.molecules)
        .join(tables.reactions, tables.reactions.c.product_id == tables.molecules.c.id)
        .join(tables.releases, tables.releases.c.id == tables.reactions.c.release_id)
        .where(
            tables.molecules.c.canonical_sha256 == sha256(canonical.encode()).digest(),
            tables.molecules.c.canonical_smiles == canonical,
            tables.releases.c.status == "PUBLISHED",
        )
        .order_by(tables.releases.c.id.desc(), tables.reactions.c.source_reaction_id)
        .limit(20)
    )
    with sessions()() as db:
        matches = db.execute(statement).mappings().all()
    archive_status, rankings = find_rankings(canonical)
    if matches or rankings:
        return StructureResult(
            source="BENCHMARK_REPLAY",
            archive_status=archive_status,
            archived_rankings=rankings,
            samples=[
                FrozenSample.model_validate({**row, "release_id": str(row["release_id"])})
                for row in matches
            ],
        )
    cache_id, outcome = cached_generation(canonical)
    try:
        stored = cache.read_completed(cache_id)
    except ValueError as error:
        raise ApiError(503, "CACHE_INTEGRITY", "Kết quả đã lưu không vượt qua kiểm tra toàn vẹn.") from error
    latency_ms = round((perf_counter() - started) * 1000, 3)
    history_id = (
        cache.record_history(user_id, cache_id, outcome, input_name, latency_ms)
        if user_id is not None
        else 0
    )
    return live_result(stored, archive_status, outcome, latency_ms, history_id)


@router.get("/examples")
def examples(principal: CurrentUser) -> list[Compound]:
    return catalog()


@router.get("/samples")
def archived_samples(
    principal: CurrentUser,
    query: str = Query(default="", max_length=1024),
    offset: int = Query(default=0, ge=0, le=5004),
) -> ArchivedPage:
    try:
        _, index = archive_snapshot()
    except (ArtifactError, BadZipFile, KeyError, OSError, ValueError) as error:
        raise ApiError(503, "PAPER_ARCHIVE_UNAVAILABLE", "Archive kết quả nghiên cứu chưa sẵn sàng.") from error
    all_ids = index.pool_rows["merged"]
    if not query:
        ids = sorted(all_ids)
    elif query.isascii() and query.isdecimal():
        reaction_id = int(query)
        ids = [reaction_id] if reaction_id in all_ids else []
    else:
        ids = index.by_product.get(sha256(query.encode()).hexdigest(), ())
    return ArchivedPage(
        total_reactions=len(all_ids),
        historical_reactions=len(index.by_id),
        matching=len(ids),
        items=[
            ArchivedPreview(reaction_id=item, product_smiles=index.by_id.get(item))
            for item in ids[offset : offset + 25]
        ],
    )


@router.get("/samples/{reaction_id}")
def archived_sample(
    principal: CurrentUser,
    reaction_id: int,
    seed: int = Query(default=SEEDS[0], ge=SEEDS[0], le=SEEDS[-1]),
) -> ArchivedRanking:
    reserve([("paper_replay", str(principal.user_id), 60, 60)])
    try:
        snapshot = archive_snapshot()
        if reaction_id not in snapshot[1].pool_rows["merged"]:
            raise ApiError(404, "PAPER_SAMPLE_NOT_FOUND", "Không tìm thấy phản ứng trong archive.")
        return comparison(snapshot, reaction_id, seed)
    except (ArtifactError, BadZipFile, KeyError, IndexError, OSError, ValueError) as error:
        raise ApiError(503, "PAPER_ARCHIVE_UNAVAILABLE", "Không đọc được kết quả nghiên cứu đã lưu.") from error


@router.post("/resolve")
def resolve(principal: CsrfUser, data: NameInput) -> list[Compound]:
    reserve([("structure_name", str(principal.user_id), 60, 20)])
    return resolve_name(data.name)


@router.post("/predict")
def predict(principal: CsrfUser, data: PredictionRequest) -> StructureResult:
    reserve([("structure_predict", str(principal.user_id), 60, 60)])
    return predict_structure(data.canonical_product, principal.user_id, data.input_name)


@router.get("/history")
def prediction_history(
    principal: CurrentUser,
    limit: int = Query(default=25, ge=1, le=100),
    before: int | None = Query(default=None, ge=1),
) -> HistoryPage:
    rows = cache.list_history(principal.user_id, limit, before)
    return HistoryPage(
        items=[HistoryItem.model_validate({**row, "id": str(row["id"])}) for row in rows],
        next_before=str(rows[-1]["id"]) if len(rows) == limit else None,
    )


@router.get("/cache/summary")
def cache_summary(principal: AdminUser) -> CacheSummary:
    data = cache.summary()
    return CacheSummary(
        states=data["states"],
        outcomes=data["outcomes"],
        failures=[CacheFailure.model_validate({**row, "id": str(row["id"])}) for row in data["failures"]],
    )

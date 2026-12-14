from sqlalchemy import and_, asc, desc, select

from app.benchmark import tables as t
from app.benchmark.source import COMPACT, RANKING_MEMBER
from app.errors import ApiError


def release(db, release_id):
    query = select(t.releases).where(t.releases.c.status == "PUBLISHED")
    if release_id is not None:
        query = query.where(t.releases.c.id == release_id)
    entry = db.execute(query.order_by(t.releases.c.id.desc()).limit(1)).mappings().first()
    if entry is None:
        raise ApiError(
            404, "BENCHMARK_UNAVAILABLE", "Chưa tìm thấy bản phát hành benchmark đã công bố."
        )
    return entry


def release_list(db):
    return (
        db.execute(
            select(t.releases)
            .where(t.releases.c.status == "PUBLISHED")
            .order_by(t.releases.c.id.desc())
            .limit(20)
        )
        .mappings()
        .all()
    )


def scoped(db, table, release_id):
    return (
        db.execute(select(table).where(table.c.release_id == release_id).order_by(table.c.id))
        .mappings()
        .all()
    )


def pool_summary(db, release_id):
    primary = (
        select(t.protocols.c.id)
        .where(t.protocols.c.release_id == release_id, t.protocols.c.code == "primary")
        .scalar_subquery()
    )
    full_test = (
        select(t.cohorts.c.id)
        .where(t.cohorts.c.release_id == release_id, t.cohorts.c.code == "full_test")
        .scalar_subquery()
    )
    base = t.pools.join(
        t.metrics, and_(t.metrics.c.pool_id == t.pools.c.id, t.metrics.c.kind == "coverage")
    )
    return (
        db.execute(
            select(
                t.pools.c.code,
                t.pools.c.source_code,
                t.pools.c.label,
                t.pools.c.prior_semantics,
                t.pools.c.candidate_cap,
                t.metrics.c.estimate,
                t.metrics.c.n_reactions,
            )
            .select_from(base)
            .where(
                t.pools.c.release_id == release_id,
                t.metrics.c.release_id == release_id,
                t.metrics.c.protocol_id == primary,
                t.metrics.c.cohort_id == full_test,
                t.metrics.c.seed == 0,
            )
            .order_by(t.pools.c.id)
        )
        .mappings()
        .all()
    )


def handles(db, release_id, protocol, cohort, pool):
    def resolve(table, code):
        return (
            db.execute(select(table).where(table.c.release_id == release_id, table.c.code == code))
            .mappings()
            .first()
        )

    proto = resolve(t.protocols, protocol)
    population = resolve(t.cohorts, cohort)
    chosen = resolve(t.pools, pool) if pool else None
    if not proto or not population or pool and not chosen:
        raise ApiError(
            422, "BENCHMARK_FILTER_INVALID", "Bộ lọc benchmark không thuộc bản phát hành."
        )
    return proto, population, chosen


def metric_rows(db, release_id, protocol_id, cohort_id, seed, pool_id, kind, metric):
    target = t.pools.alias("target_pool")
    comparator = t.pools.alias("comparator")
    base = (
        t.metrics.join(target, t.metrics.c.pool_id == target.c.id)
        .outerjoin(comparator, t.metrics.c.comparison_pool_id == comparator.c.id)
        .join(t.artifacts, t.metrics.c.artifact_id == t.artifacts.c.id)
    )
    query = (
        select(
            t.metrics,
            target.c.code.label("pool_code"),
            comparator.c.code.label("comparison_pool_code"),
            t.artifacts.c.code.label("artifact_code"),
            t.artifacts.c.expected_checksum.label("artifact_sha256"),
        )
        .select_from(base)
        .where(
            t.metrics.c.release_id == release_id,
            t.metrics.c.protocol_id == protocol_id,
            t.metrics.c.cohort_id == cohort_id,
        )
    )
    if seed:
        query = query.where(
            (t.metrics.c.seed == seed) | ((t.metrics.c.seed == 0) & (t.metrics.c.n_seeds == 0))
        )
    else:
        query = query.where(t.metrics.c.seed == 0)
    if pool_id is not None:
        query = query.where(t.metrics.c.pool_id == pool_id)
    if kind:
        query = query.where(t.metrics.c.kind == kind)
    if metric:
        query = query.where(t.metrics.c.metric == metric)
    return (
        db.execute(
            query.order_by(
                target.c.id,
                t.metrics.c.kind,
                t.metrics.c.metric,
                t.metrics.c.arm,
                t.metrics.c.ci_method,
            ).limit(500)
        )
        .mappings()
        .all()
    )


def reaction_rows(db, release_id, limit, cursor, exact, pool, coverage, reverse):
    base = t.reactions
    if pool is not None or coverage is not None:
        if pool is None:
            raise ApiError(422, "BENCHMARK_FILTER_INVALID", "Chọn pool khi lọc reference coverage.")
        base = base.join(
            t.lists,
            and_(
                t.lists.c.release_id == release_id,
                t.lists.c.reaction_id == t.reactions.c.id,
                t.lists.c.pool_id == pool,
            ),
        )
    field = t.reactions.c.source_reaction_id
    query = (
        select(
            field.label("reaction_id"), t.reactions.c.product_smiles, t.reactions.c.reaction_class
        )
        .select_from(base)
        .where(t.reactions.c.release_id == release_id)
    )
    if cursor is not None:
        query = query.where(field < cursor if reverse else field > cursor)
    if exact is not None:
        query = query.where(field == exact)
    if coverage is not None:
        query = query.where(t.lists.c.covered == coverage)
    return (
        db.execute(query.order_by(desc(field) if reverse else asc(field)).limit(limit + 1))
        .mappings()
        .all()
    )


def reaction_detail(db, release_id, source_id):
    query = (
        select(
            t.reactions,
            t.molecules.c.canonical_smiles.label("canonical_product"),
            t.precursors.c.canonical_identity.label("reference_identity"),
        )
        .join(t.molecules, t.reactions.c.product_id == t.molecules.c.id)
        .join(t.precursors, t.reactions.c.reference_set_id == t.precursors.c.id)
        .where(
            t.reactions.c.release_id == release_id, t.reactions.c.source_reaction_id == source_id
        )
    )
    details = db.execute(query).mappings().first()
    if not details:
        raise ApiError(404, "REACTION_NOT_FOUND", "Phản ứng không thuộc dữ liệu reaction đã nhập.")
    return details


def list_details(db, release_id, reaction_id, protocol_id, seed):
    scopes = t.pools.outerjoin(
        t.lists,
        and_(
            t.lists.c.release_id == release_id,
            t.lists.c.pool_id == t.pools.c.id,
            t.lists.c.reaction_id == reaction_id,
        ),
    )
    values = scopes.outerjoin(
        t.ranks,
        and_(
            t.ranks.c.list_id == t.lists.c.id,
            t.ranks.c.protocol_id == protocol_id,
            t.ranks.c.seed == seed,
        ),
    )
    lists = (
        db.execute(
            select(
                t.pools.c.code.label("pool_code"),
                t.pools.c.prior_semantics,
                t.lists.c.id,
                t.lists.c.status,
                t.lists.c.covered,
                t.ranks.c.seed,
                t.ranks.c.prior_rank,
                t.ranks.c.baseline_rank,
                t.ranks.c.augmented_rank,
            )
            .select_from(values)
            .where(t.pools.c.release_id == release_id)
            .order_by(t.pools.c.id)
        )
        .mappings()
        .all()
    )
    list_ids = [item["id"] for item in lists if item["id"] is not None]
    candidates = (
        db.execute(
            select(t.candidates)
            .where(t.candidates.c.list_id.in_(list_ids))
            .order_by(
                t.candidates.c.list_id,
                t.candidates.c.prior_rank,
            )
        )
        .mappings()
        .all()
    )
    return lists, candidates


def compact_provenance(db, release_id, reaction_id):
    artifact = db.execute(
        select(t.artifacts.c.code, t.artifacts.c.expected_checksum).where(
            t.artifacts.c.release_id == release_id,
            t.artifacts.c.code == "research-code",
        )
    ).one()
    return [
        dict(
            artifact_code=artifact.code,
            artifact_sha256=artifact.expected_checksum,
            member=name,
            locator=f"reaction_id={reaction_id}",
        )
        for name in (COMPACT + "reactions.csv", COMPACT + "candidate_pools.jsonl", RANKING_MEMBER)
    ]


def admin_page(db, table, limit, cursor):
    query = select(
        table,
        t.releases.c.version,
        t.releases.c.doi,
        t.releases.c.git_commit,
    ).join(t.releases, table.c.release_id == t.releases.c.id)
    if cursor is not None:
        query = query.where(table.c.id < cursor)
    return db.execute(query.order_by(table.c.id.desc()).limit(limit + 1)).mappings().all()

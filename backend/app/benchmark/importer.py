from collections import defaultdict
from collections.abc import Iterable
from itertools import batched
from math import isclose
from zipfile import ZipFile

from sqlalchemy import insert, select
from sqlalchemy.dialects.mysql import insert as mysql_insert

from app.benchmark import tables as t
from app.benchmark.source import (
    ARMS,
    COMPACT,
    POOLS,
    PROTOCOLS,
    RANK_FIELDS,
    RANKING_MEMBER,
    REACTION_FIELDS,
    SEEDS,
    finite,
    member_csv,
    member_jsonl,
    require,
    sha,
    verify_compact,
)
from app.benchmark.statistics import (
    CROSSED,
    common_metrics,
    coverage_rows,
    effect_rows,
    performance,
)


def write(connection, table, rows: Iterable[dict]) -> int:
    inserted = 0
    for batch in batched(rows, 1000):
        connection.execute(insert(table), list(batch))
        inserted += len(batch)
    return inserted


def ids(connection, table, release, field="code") -> dict:
    return dict(
        connection.execute(
            select(table.c[field], table.c.id).where(table.c.release_id == release)
        ).all()
    )


def text_value(raw) -> str:
    require(isinstance(raw, str) and 0 < len(raw.encode("utf-8")) <= 15000, "INVALID_SOURCE_TEXT")
    return raw


def identity(raw) -> str:
    parts = text_value(raw).split(".")
    require(all(parts), "INVALID_PRECURSOR_IDENTITY")
    return ".".join(sorted(parts))


def identity_ids(connection, table, digest_name, value_name, values):
    code, value = table.c[digest_name], table.c[value_name]
    mapped = {}
    for batch in batched(values, 1000):
        content = {sha(item): item for item in batch}
        require(len(content) == len(batch), "IDENTITY_HASH_COLLISION")
        stmt = mysql_insert(table)
        connection.execute(
            stmt.on_duplicate_key_update(id=table.c.id),
            [{digest_name: digest, value_name: item} for digest, item in content.items()],
        )
        records = connection.execute(select(code, value, table.c.id).where(code.in_(content))).all()
        require(len(records) == len(content), "IDENTITY_LOOKUP_MISMATCH")
        for digest, item, pk in records:
            require(item == content[digest], "IDENTITY_HASH_COLLISION")
            mapped[item] = pk
    return mapped


def reactions_from(code, count):
    data = {}
    for row in member_csv(code, COMPACT + "reactions.csv", REACTION_FIELDS):
        source_id = int(row["reaction_id"])
        require(
            row["source_split"] == "test" and source_id >= 0 and source_id not in data,
            "REACTION_ID_MISMATCH",
        )
        for field in REACTION_FIELDS[3:]:
            text_value(row[field])
        data[source_id] = row
    require(len(data) == count, "REACTION_COUNT_MISMATCH")
    return data


def candidate_data(code, reaction_data, compact):
    pre = {row["canonical_reference_reactants"] for row in reaction_data.values()}
    list_meta = {}
    count = 0
    for row in member_jsonl(code, COMPACT + "candidate_pools.jsonl"):
        source_id, pool = row["reaction_id"], row["pool"]
        key = (source_id, pool)
        require(
            type(source_id) is int
            and pool in POOLS
            and key not in list_meta
            and source_id in reaction_data,
            "LIST_ID_MISMATCH",
        )
        reaction = reaction_data[source_id]
        require(
            row["product_smiles"] in {reaction["product_smiles"], reaction["canonical_product"]},
            "LIST_PRODUCT_MISMATCH",
        )
        entries = row["candidates"]
        require(
            isinstance(entries, list) and 1 <= len(entries) <= compact["candidate_cap"],
            "CANDIDATE_CAP_MISMATCH",
        )
        seen = {}
        for position, candidate in enumerate(entries, 1):
            candidate_id = identity(candidate["reactants_smiles"])
            require(
                candidate["prior_rank"] == position and candidate_id not in seen,
                "CANDIDATE_ORDER_MISMATCH",
            )
            prior = finite(candidate["prior"])
            if pool != "historical_cap10":
                require(
                    0 <= prior <= 1
                    and all(
                        candidate.get(field) in (0, 1)
                        for field in ("source_aizynthfinder", "source_localretro")
                    ),
                    "PRIOR_OR_SOURCE_MISMATCH",
                )
            seen[candidate_id] = position
        reference = reaction["canonical_reference_reactants"]
        require(reference in seen, "COMMON_REFERENCE_NOT_COVERED")
        pre.update(seen)
        list_meta[key] = (len(entries), seen[reference])
        count += len(entries)
    require(
        len(list_meta) == compact["candidate_lists"] == len(reaction_data) * len(POOLS)
        and count == compact["candidate_records"],
        "CANDIDATE_COUNT_MISMATCH",
    )
    return pre, list_meta


def rankings_from(code, list_meta, list_ids, release, protocol, sums, seeds_seen):
    low_seed = SEEDS[0]
    for source in member_csv(code, RANKING_MEMBER, RANK_FIELDS):
        key = (int(source["reaction_id"]), source["pool"])
        require(key in list_meta, "RANK_LIST_ID_MISMATCH")
        length, prior = list_meta[key]
        seed = int(source["seed"])
        received = [int(source[f"{arm}_reference_rank"]) for arm in ARMS]
        require(
            seed in SEEDS
            and length == int(source["candidate_count"])
            and received[0] == prior
            and all(1 <= rank <= length for rank in received),
            "REFERENCE_RANK_MISMATCH",
        )
        bit = 1 << (seed - low_seed)
        require(not (seeds_seen[key] & bit), "DUPLICATE_REFERENCE_RANK")
        seeds_seen[key] |= bit
        for arm, rank in zip(ARMS, received, strict=True):
            totals = sums[(key[1], arm, seed)]
            for index, k in enumerate((1, 3, 5, 10)):
                totals[index] += int(rank <= k)
            totals[4] += 1 / rank
        yield dict(
            release_id=release,
            list_id=list_ids[key],
            protocol_id=protocol,
            seed=seed,
            prior_rank=received[0],
            baseline_rank=received[1],
            augmented_rank=received[2],
        )


def import_release(connection, manifest, code_path, pred_path, release, artifacts, progress):
    with ZipFile(code_path) as code, ZipFile(pred_path) as predictions:
        compact = verify_compact(code, manifest)
        common_count = int(compact["reactions"])
        coverage = coverage_rows(code)
        total, _, _ = next(iter(coverage.values()))
        require(0 < common_count <= total, "COMMON_DENOMINATOR_MISMATCH")
        statistic_rows, model_rows = performance(code, predictions, coverage)
        statistic_rows += effect_rows(code, predictions, coverage, common_count)
        reaction_data = reactions_from(code, common_count)
        require(
            len({row["canonical_product"] for row in reaction_data.values()})
            == compact["product_clusters"],
            "PRODUCT_CLUSTER_COUNT",
        )
        all_precursors, list_meta = candidate_data(code, reaction_data, compact)
        progress("VALIDATED", {"reactions": common_count, "candidate_lists": len(list_meta)})

        write(
            connection,
            t.pools,
            (
                dict(
                    release_id=release,
                    source_code=key,
                    code=value[0],
                    label=value[1],
                    prior_semantics=value[2],
                    candidate_cap=manifest.compared_cap,
                )
                for key, value in POOLS.items()
            ),
        )
        pool_ids = ids(connection, t.pools, release, "source_code")
        write(
            connection,
            t.protocols,
            (
                dict(
                    release_id=release,
                    code=key,
                    label=value[0],
                    kind=value[1],
                    source_codes=value[2],
                    seeds=SEEDS,
                )
                for key, value in PROTOCOLS.items()
            ),
        )
        protocol_ids = ids(connection, t.protocols, release)
        write(
            connection,
            t.cohorts,
            (
                dict(
                    release_id=release,
                    code=key,
                    label=label,
                    definition=definition,
                    reactions=count,
                )
                for key, label, definition, count in (
                    (
                        "full_test",
                        "Toàn bộ official test",
                        "Official test; reference không được cover đóng góp 0 cho end-to-end.",
                        total,
                    ),
                    (
                        "own_covered",
                        "Covered theo từng pool",
                        "Chỉ phản ứng có recorded reference trong danh sách cap-10 của pool được chọn.",
                        None,
                    ),
                    (
                        "common_covered",
                        "Common covered",
                        "Giao các phản ứng có recorded reference trong cả bốn pool cap-10.",
                        common_count,
                    ),
                )
            ),
        )
        cohort_ids = ids(connection, t.cohorts, release)
        product_ids = identity_ids(
            connection,
            t.molecules,
            "canonical_sha256",
            "canonical_smiles",
            {row["canonical_product"] for row in reaction_data.values()},
        )
        precursor_ids = identity_ids(
            connection, t.precursors, "identity_sha256", "canonical_identity", all_precursors
        )
        write(
            connection,
            t.reactions,
            (
                dict(
                    release_id=release,
                    source_reaction_id=key,
                    split="test",
                    reaction_class=value["reaction_class"] or None,
                    product_id=product_ids[value["canonical_product"]],
                    reference_set_id=precursor_ids[value["canonical_reference_reactants"]],
                    product_smiles=value["product_smiles"],
                    reference_smiles=value["reference_reactants_smiles"],
                )
                for key, value in reaction_data.items()
            ),
        )
        reaction_ids = ids(connection, t.reactions, release, "source_reaction_id")
        write(
            connection,
            t.lists,
            (
                dict(
                    release_id=release,
                    reaction_id=reaction_ids[reaction],
                    pool_id=pool_ids[pool],
                    candidate_count=value[0],
                    covered=True,
                    status="AVAILABLE",
                )
                for (reaction, pool), value in list_meta.items()
            ),
        )
        inverse_reactions = {pk: key for key, pk in reaction_ids.items()}
        inverse_pools = {pk: key for key, pk in pool_ids.items()}
        list_ids = {
            (inverse_reactions[item.reaction_id], inverse_pools[item.pool_id]): item.id
            for item in connection.execute(
                select(t.lists.c.id, t.lists.c.reaction_id, t.lists.c.pool_id).where(
                    t.lists.c.release_id == release
                )
            )
        }
        entry_count = write(
            connection,
            t.candidates,
            (
                dict(
                    list_id=list_ids[(source["reaction_id"], source["pool"])],
                    prior_rank=candidate["prior_rank"],
                    precursor_id=precursor_ids[identity(candidate["reactants_smiles"])],
                    reactants_smiles=candidate["reactants_smiles"],
                    prior=finite(candidate["prior"]),
                    source_aizynthfinder=candidate.get("source_aizynthfinder"),
                    source_localretro=candidate.get("source_localretro"),
                )
                for source in member_jsonl(code, COMPACT + "candidate_pools.jsonl")
                for candidate in source["candidates"]
            ),
        )
        progress("CANDIDATES", {"candidate_entries": entry_count})

        sums = defaultdict(lambda: [0, 0, 0, 0, 0.0])
        seen = defaultdict(int)
        rank_count = write(
            connection,
            t.ranks,
            rankings_from(
                code,
                list_meta,
                list_ids,
                release,
                protocol_ids["primary"],
                sums,
                seen,
            ),
        )
        require(
            rank_count == compact["rank_rows"] == len(list_meta) * len(SEEDS)
            and len(seen) == len(list_meta)
            and all(mask == (1 << len(SEEDS)) - 1 for mask in seen.values()),
            "REFERENCE_RANK_COUNT_MISMATCH",
        )
        common_rows = common_metrics(code, sums, common_count)
        validate_transfer(statistic_rows, common_rows)
        statistic_rows += common_rows
        progress("REFERENCE_RANKS", {"reference_ranking_records": rank_count})
        model_count = write(
            connection,
            t.models,
            (
                dict(
                    release_id=release,
                    protocol_id=protocol_ids[protocol],
                    pool_id=pool_ids[pool],
                    arm=arm,
                    seed=seed,
                    source_protocol=source_protocol,
                    source_member=member,
                )
                for (protocol, pool, arm, seed), (source_protocol, member) in model_rows.items()
            ),
        )
        metric_count = write(
            connection,
            t.metrics,
            (
                metric_record(value, release, pool_ids, protocol_ids, cohort_ids, artifacts)
                for value in statistic_rows
            ),
        )
        return dict(
            reactions=len(reaction_data),
            candidate_lists=len(list_meta),
            candidate_entries=entry_count,
            reference_ranking_records=rank_count,
            metrics=metric_count,
            model_metadata=model_count,
            pools=len(pool_ids),
            protocols=len(protocol_ids),
            seeds=len(SEEDS),
            full_test_reactions=total,
            covered=common_count,
        )


def metric_record(value, release, pools, protocols, cohorts, artifacts):
    record = value.copy()
    pool = record.pop("pool")
    comparison = record.pop("comparison")
    protocol = record.pop("protocol")
    cohort = record.pop("cohort")
    stable = (
        pool,
        comparison,
        protocol,
        cohort,
        record["seed"],
        record["kind"],
        record["metric"],
        record["arm"],
        record["ci_method"],
    )
    return dict(
        **record,
        release_id=release,
        pool_id=pools[pool],
        comparison_pool_id=pools.get(comparison),
        protocol_id=protocols[protocol],
        cohort_id=cohorts[cohort],
        key_hash=sha(repr(stable)),
        artifact_id=artifacts[
            "research-code" if record["source_member"].startswith("code/") else "frozen-results"
        ],
    )


def validate_transfer(statistic_rows, common_rows):
    averages = {
        (record["pool"], record["metric"], record["arm"]): record["estimate"]
        for record in common_rows
        if record["seed"] == 0
    }
    for row in statistic_rows:
        if (
            row["protocol"] == "primary"
            and row["kind"] == "transfer"
            and row["ci_method"] == CROSSED
        ):

            def increment(pool):
                return (
                    averages[(pool, row["metric"], "augmented")]
                    - averages[(pool, row["metric"], "baseline")]
                )

            difference = increment(row["pool"]) - increment("historical_cap10")
            require(isclose(difference, row["estimate"], abs_tol=1e-10), "COMMON_TRANSFER_MISMATCH")

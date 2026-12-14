from collections import defaultdict
from math import fsum, isclose
from zipfile import ZipFile

from app.benchmark.source import (
    ARMS,
    KEYS,
    POOLS,
    RANKING_MEMBER,
    SEEDS,
    finite,
    member_csv,
    member_json,
    require,
)

OUT = "code/outputs/"
TRANSFER = OUT + "transfer_analysis/"
HIST = OUT + "historical_anchor/numerical_freeze_v2/"
RESULTS = "predictions_and_statistics/"
CROSSED = "crossed-product-seed-bootstrap"
PRODUCT = "product-cluster-bootstrap"


def row(
    pool,
    cohort,
    kind,
    metric,
    arm,
    value,
    count,
    source,
    locator,
    *,
    protocol="primary",
    seed=0,
    n_seeds=20,
    interval=None,
    comparison=None,
    derived=False,
):
    value = finite(value)
    require(count > 0 and abs(value) <= 1, "METRIC_RANGE")
    low, high, method = (None, None, None) if interval is None else interval
    if low is not None:
        low, high = finite(low), finite(high)
        require(-1 <= low <= high <= 1, "CI_RANGE")
    return dict(
        pool=pool,
        cohort=cohort,
        kind=kind,
        metric=metric,
        arm=arm,
        estimate=value,
        n_reactions=count,
        source_member=source,
        source_locator=locator,
        protocol=protocol,
        seed=seed,
        n_seeds=n_seeds,
        ci_low=low,
        ci_high=high,
        ci_method=method,
        comparison=comparison,
        source_kind="DERIVED_FROM_FROZEN" if derived else "FROZEN_ARTIFACT",
        unit="PROPORTION" if kind in {"coverage", "performance"} else "PROPORTION_DIFFERENCE",
    )


def coverage_rows(code):
    path = TRANSFER + "m2_pool_shift/m2_coverage_selection_audit.csv"
    rows = {}
    for source in member_csv(code, path):
        if source["scope"] == "own_top10_coverage":
            pool = source["pool"]
            total = int(source["denominator"])
            covered = int(source["covered_reactions"])
            require(
                pool in POOLS
                and pool not in rows
                and isclose(covered / total, finite(source["coverage_fraction"])),
                "COVERAGE_MISMATCH",
            )
            rows[pool] = (
                total,
                covered,
                row(
                    pool,
                    "full_test",
                    "coverage",
                    "coverage",
                    "prior",
                    source["coverage_fraction"],
                    total,
                    path,
                    f"scope=own_top10_coverage;pool={pool}",
                    n_seeds=0,
                ),
            )
    require(
        rows.keys() == POOLS.keys() and len({record[0] for record in rows.values()}) == 1,
        "COVERAGE_SCOPE",
    )
    return rows


def seed_values(pred, path, pool, total, covered):
    data = member_json(pred, path)
    series = data["per_seed_metrics"]
    require(series.keys() == {"baseline", "augmented"}, "ARM_COVERAGE_MISMATCH")
    expected_seeds = {str(seed) for seed in SEEDS}
    historical = pool == "historical_cap10"
    if not historical:
        require(
            data["pool_name"] == pool
            and data["test_reactions_covered"] == covered
            and data["test_reactions_total"] == total
            and data["candidate_cap"] == 10,
            "EVALUATION_SCOPE",
        )
    for arm, values in series.items():
        require(values.keys() == expected_seeds, "SEED_RANGE_MISMATCH")
        for seed, item in values.items():
            if historical:
                require(item["n_test_reactions"] == covered, "EVALUATION_SCOPE")
                conditional = {key: item[key] for key in KEYS}
                full = {key: finite(item[key]) * covered / total for key in KEYS}
            else:
                conditional, full = item["within_pool"], item["end_to_end"]
                require(
                    conditional["denominator"] == covered and full["denominator"] == total,
                    "EVALUATION_SCOPE",
                )
            for metric in KEYS:
                c, e = finite(conditional[metric]), finite(full[metric])
                require(
                    0 <= c <= 1 and isclose(e, c * covered / total, abs_tol=1e-12),
                    "DENOMINATOR_MISMATCH",
                )
                yield arm, int(seed), metric, c, e, historical, data["protocol_id"]


def performance(code, pred, coverage):
    groups = defaultdict(list)
    models = {}
    values = []
    prior_path = TRANSFER + "j1_j2_filtered_v2/j1_prior_only.csv"
    for record in coverage.values():
        values.append(record[2])
    prior_rows = {
        (record["pool"], record["scope"]): record for record in member_csv(code, prior_path)
    }
    for protocol, prefix, selected in [
        ("primary", "primary", POOLS),
        ("n3", "N3_S3", ("aizynthfinder_only", "localretro_only", "merged")),
        ("s4", "N3_S4_final", ("localretro_only", "merged")),
    ]:
        for pool in selected:
            total, covered, _ = coverage[pool]
            file_pool = "historical" if pool == "historical_cap10" else pool
            suffix = "" if protocol == "primary" else "/test_results"
            path = f"{RESULTS}{prefix}/{file_pool}{suffix}/manifest.json"
            for arm, seed, metric, conditional, full, historical, source_protocol in seed_values(
                pred, path, pool, total, covered
            ):
                models[(protocol, pool, arm, seed)] = (source_protocol, path)
                for scope, estimate, count in (
                    ("own_covered", conditional, covered),
                    ("full_test", full, total),
                ):
                    value = row(
                        pool,
                        scope,
                        "performance",
                        metric,
                        arm,
                        estimate,
                        count,
                        path,
                        f"per_seed_metrics/{arm}/{seed}/{scope}/{metric}",
                        protocol=protocol,
                        seed=seed,
                        n_seeds=1,
                        derived=historical and scope == "full_test",
                    )
                    values.append(value)
                    groups[(protocol, pool, scope, metric, arm)].append(value)
            if protocol == "primary":
                prior = prior_rows[(pool, "own_covered")]
                require(int(prior["n_reactions"]) == covered, "PRIOR_DENOMINATOR_MISMATCH")
                for metric in KEYS:
                    values.append(
                        row(
                            pool,
                            "own_covered",
                            "performance",
                            metric,
                            "prior",
                            prior[metric],
                            covered,
                            prior_path,
                            f"{pool}/own_covered/{metric}",
                            n_seeds=0,
                        )
                    )
                    values.append(
                        row(
                            pool,
                            "full_test",
                            "performance",
                            metric,
                            "prior",
                            finite(prior[metric]) * covered / total,
                            total,
                            prior_path,
                            f"{pool}/own_covered/{metric} × coverage",
                            n_seeds=0,
                            derived=True,
                        )
                    )
    for source_rows in groups.values():
        require({value["seed"] for value in source_rows} == set(SEEDS), "SEED_RANGE_MISMATCH")
        first = source_rows[0]
        values.append(
            {
                **first,
                "seed": 0,
                "n_seeds": len(SEEDS),
                "estimate": fsum(value["estimate"] for value in source_rows) / len(SEEDS),
                "source_kind": "DERIVED_FROM_FROZEN",
                "source_locator": f"per_seed_metrics/{first['arm']}/paired-mean/{first['cohort']}/{first['metric']}",
            }
        )
    compare_official(code, values)
    return values, models


def compare_official(code, values):
    by_key = {
        (value["pool"], value["cohort"], value["arm"], value["metric"]): value["estimate"]
        for value in values
        if value["protocol"] == "primary" and value["kind"] == "performance" and value["seed"] == 0
    }
    arms = {"candidate_prior": "prior", "prior_2d": "baseline", "prior_2d_unimol": "augmented"}
    path = TRANSFER + "figure_inputs/operational_performance.csv"
    result_rows = list(member_csv(code, path))
    require(len(result_rows) == 12, "PRIMARY_FIGURE_ROWS_MISMATCH")
    for result in result_rows:
        for scope, field in (("own_covered", "within_pool_top1"), ("full_test", "end_to_end_top1")):
            expected = finite(result[field])
            require(
                isclose(
                    expected,
                    by_key[(result["pool"], scope, arms[result["system"]], "top1")],
                    abs_tol=1e-11,
                ),
                "PRIMARY_FIGURE_MISMATCH",
            )


def effect_rows(code, pred, coverage, common):
    output = []
    path = HIST + "paired_effects.csv"
    for record in member_csv(code, path):
        if record["analysis_id"] == "G1":
            method = CROSSED if record["scope"] == "seed_marginal" else PRODUCT
            output.append(
                row(
                    "historical_cap10",
                    "own_covered",
                    "increment",
                    record["metric"],
                    "difference",
                    record["effect"],
                    int(record["n_reactions"]),
                    path,
                    f"G1/{record['scope']}/{record['metric']}",
                    interval=(record["ci95_low"], record["ci95_high"], method),
                )
            )
    path = TRANSFER + "k1/k1_truncated_pool_effects.csv"
    for record in member_csv(code, path):
        pool = record["pool"]
        require(
            (int(record["total"]), int(record["covered"])) == coverage[pool][:2],
            "K1_DENOMINATOR_MISMATCH",
        )
        for key, method in (("seed_marginal", CROSSED), ("product_cluster", PRODUCT)):
            output.append(
                row(
                    pool,
                    "own_covered",
                    "increment",
                    record["metric"],
                    "difference",
                    record["effect"],
                    int(record["covered"]),
                    path,
                    f"{pool}/{record['metric']}/{key}",
                    interval=(record[f"{key}_ci95_low"], record[f"{key}_ci95_high"], method),
                )
            )
    for filename, column, method in (
        ("m2b_transfer_inference/m2b_transfer_loss_inference.csv", "product_cluster", PRODUCT),
        ("final_round/N5/n5_crossed_transfer_intervals.csv", "crossed_product_seed", CROSSED),
    ):
        path = TRANSFER + filename
        records = list(member_csv(code, path))
        require(len(records) == 6, "TRANSFER_SCOPE_MISMATCH")
        for record in records:
            require(int(record["n_reactions"]) == common, "COMMON_DENOMINATOR_MISMATCH")
            output.append(
                row(
                    record["pool"],
                    "common_covered",
                    "transfer",
                    record["metric"],
                    "difference",
                    record["mean_transfer_loss"],
                    common,
                    path,
                    f"{record['pool']}/{record['metric']}",
                    interval=(record[f"{column}_ci95_low"], record[f"{column}_ci95_high"], method),
                    comparison="historical_cap10",
                )
            )
    for protocol, filename in (("n3", "N3_S3"), ("n4", "N4")):
        path = f"{TRANSFER}final_round/{filename}/transfer_effects.csv"
        for record in member_csv(code, path):
            require(int(record["common_reactions"]) == common, "COMMON_DENOMINATOR_MISMATCH")
            for key, method in (("product", PRODUCT), ("crossed", CROSSED)):
                output.append(
                    row(
                        record["pool"],
                        "common_covered",
                        "transfer",
                        record["metric"],
                        "difference",
                        record["transfer_loss"],
                        common,
                        path,
                        f"{record['pool']}/{record['metric']}/{key}",
                        protocol=protocol,
                        interval=(record[f"{key}_ci95_low"], record[f"{key}_ci95_high"], method),
                        comparison="historical_cap10",
                    )
                )
    path = TRANSFER + "final_round/N2/cross_inference_effects.csv"
    n2 = member_json(pred, RESULTS + "N2/manifest.json")["scope"]
    require(n2["common_reactions"] == common and tuple(n2["seeds"]) == SEEDS, "N2_SCOPE_MISMATCH")
    for record in member_csv(code, path):
        for key, method in (("product", PRODUCT), ("crossed", CROSSED)):
            output.append(
                row(
                    record["evaluation_pool"],
                    "common_covered",
                    "cross_inference",
                    record["metric"],
                    "difference",
                    record["effect"],
                    common,
                    path,
                    f"{record['training_pool']}/{record['evaluation_pool']}/{record['metric']}/{key}",
                    protocol="n2",
                    interval=(record[f"{key}_ci95_low"], record[f"{key}_ci95_high"], method),
                    comparison=record["training_pool"],
                )
            )
    for pool in ("localretro_only", "merged"):
        path = f"{RESULTS}N3_S4_final/{pool}/statistics.json"
        stats = member_json(pred, path)
        for record in stats["common_transfer"]:
            require(int(record["common_reactions"]) == common, "COMMON_DENOMINATOR_MISMATCH")
            for key, method in (("product", PRODUCT), ("crossed", CROSSED)):
                output.append(
                    row(
                        pool,
                        "common_covered",
                        "transfer",
                        record["metric"],
                        "difference",
                        record["transfer_loss"],
                        common,
                        path,
                        f"common_transfer/{record['metric']}/{key}",
                        protocol="s4",
                        interval=(record[f"{key}_ci95_low"], record[f"{key}_ci95_high"], method),
                        comparison="historical_cap10",
                    )
                )
        for metric, record in stats["own_pool_effects"].items():
            for key, method in (("product", PRODUCT), ("crossed", CROSSED)):
                part = record[key]
                output.append(
                    row(
                        pool,
                        "own_covered",
                        "increment",
                        metric,
                        "difference",
                        part["effect"],
                        coverage[pool][1],
                        path,
                        f"own_pool_effects/{metric}/{key}",
                        protocol="s4",
                        interval=(part["ci95_low"], part["ci95_high"], method),
                    )
                )
    return output


def common_metrics(code: ZipFile, sums, count):
    prior_path = TRANSFER + "j1_j2_filtered_v2/j1_prior_only.csv"
    prior = {
        entry["pool"]: entry
        for entry in member_csv(code, prior_path)
        if entry["scope"] == "common_four_pool_covered"
    }
    output = []
    for pool in POOLS:
        require(int(prior[pool]["n_reactions"]) == count, "COMMON_DENOMINATOR_MISMATCH")
        for arm in ARMS:
            for i, metric in enumerate(KEYS):
                scores = [sums[(pool, arm, seed)][i] / count for seed in SEEDS]
                value = fsum(scores) / len(scores)
                if arm == "prior":
                    require(
                        isclose(value, finite(prior[pool][metric]), abs_tol=1e-10),
                        "COMMON_PRIOR_MISMATCH",
                    )
                    output.append(
                        row(
                            pool,
                            "common_covered",
                            "performance",
                            metric,
                            arm,
                            prior[pool][metric],
                            count,
                            prior_path,
                            f"{pool}/common_four_pool_covered/{metric}",
                            n_seeds=0,
                        )
                    )
                else:
                    for seed, estimate in zip(SEEDS, scores, strict=True):
                        output.append(
                            row(
                                pool,
                                "common_covered",
                                "performance",
                                metric,
                                arm,
                                estimate,
                                count,
                                RANKING_MEMBER,
                                f"{pool}/{arm}/{seed}/{metric}",
                                seed=seed,
                                n_seeds=1,
                                derived=True,
                            )
                        )
                    output.append(
                        row(
                            pool,
                            "common_covered",
                            "performance",
                            metric,
                            arm,
                            value,
                            count,
                            RANKING_MEMBER,
                            f"{pool}/{arm}/paired-mean/{metric}",
                            derived=True,
                        )
                    )
    return output

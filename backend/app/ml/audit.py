import argparse
import json
import platform
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile

import numpy as np
import torch
from torch.nn.functional import linear, relu

from app.benchmark.source import COMPACT
from app.benchmark.storage import load_manifest, verify_file
from app.ml import contract as c
from app.ml.alignment import identities, inspect_alignment
from app.ml.engine import load_arm, score_matrix
from app.ml.features import normalize
from app.ml.verify import (
    check_models,
    compare_prediction,
    frozen_features,
    frozen_predictions,
    read_compact,
)


def score_details(candidates, scores, row):
    order = identities(json.loads(row["reranked_candidates_json"]))
    frozen = dict(zip(order, json.loads(row["reranked_scores_json"]), strict=True))
    positions = {value: i for i, value in enumerate(order, start=1)}
    ranked = np.argsort(-scores, kind="stable")
    runtime_positions = {int(ix): i for i, ix in enumerate(ranked, start=1)}
    result = []
    for ix, (smiles, _) in enumerate(candidates):
        key = c.identity(smiles)
        expected, new = frozen[key], float(scores[ix])
        error = abs(new - expected)
        bound = float(8 * np.finfo(np.float32).eps) * max(1, abs(expected))
        result.append(
            {
                "candidate_sha256": c.fingerprint(key),
                "prior_rank": ix + 1,
                "frozen_rank": positions[key],
                "runtime_rank": runtime_positions[ix],
                "frozen_score": expected,
                "runtime_score": new,
                "absolute_error": error,
                "relative_error": error / abs(expected) if expected != 0 else None,
                "tolerance": bound,
                "outside_tolerance": error > bound,
            }
        )
    return result


def diagnostic_scores(matrix, model):
    network, mean, std = model
    normalized = normalize(matrix, "baseline", mean, std)
    inputs = torch.from_numpy(normalized)
    first, _, last = network.net
    with torch.inference_mode():
        contiguous = network(torch.from_numpy(np.ascontiguousarray(normalized))).numpy()
        single = torch.cat([network(row[None, :]) for row in inputs]).numpy()
        hidden = relu(linear(inputs.double(), first.weight.double(), first.bias.double()))
        double = linear(hidden, last.weight.double(), last.bias.double()).squeeze(-1).numpy()
    return {
        "source_contiguous_f32": contiguous,
        "single_candidate_f32": single,
        "f64_linear_after_f32_normalization": double,
    }


def update_totals(counter, data):
    for key, value in data.items():
        counter[key] = max(counter[key], value) if key.startswith("max_") else counter[key] + value


def metrics(ranks):
    return {
        "denominator": len(ranks),
        "mrr": float(np.mean(1 / ranks)),
        **{f"top_{k}": int(np.count_nonzero(ranks <= k)) for k in (1, 3, 5, 10)},
    }


def audit(inbox, out, m3_path):
    started = perf_counter()
    torch.set_num_threads(1)
    m3 = json.loads(m3_path.read_bytes())
    assets = {asset.id: asset for asset in load_manifest(c.RELEASE).assets}
    archives = {}
    for key, sha256 in m3["archives"].items():
        asset = assets[key]
        path = inbox / asset.filename
        c.require(asset.sha256 == sha256, "AUDIT_M3_ARCHIVE")
        verify_file(path, asset)
        archives[key] = path
    c.require(
        platform.system() == "Linux" and torch.__version__ == c.TORCH_VERSION, "AUDIT_RUNTIME"
    )
    issues, exclusions, seen = [], {}, set()
    candidates_histogram, ranks = defaultdict(Counter), defaultdict(list)
    observations, totals = defaultdict(list), defaultdict(Counter)
    with TemporaryDirectory() as directory:
        temp = Path(directory)
        with ZipFile(archives["research-code"]) as archive:
            reactions, compact, references = read_compact(archive)
            compact_manifest = json.loads(archive.read(COMPACT + "manifest.json"))
        with ZipFile(archives["selected-models"]) as archive:
            check_models(archive, temp)
        with ZipFile(archives["frozen-results"]) as archive:
            predictions = frozen_predictions(archive, temp)
        models = {arm: load_arm(temp, arm) for arm in c.COLUMNS}
        with ZipFile(archives["ranker-features"]) as archive:
            for rid, product, candidates, matrix in frozen_features(archive, temp):
                c.require(rid not in seen, "AUDIT_DUPLICATE_REACTION")
                seen.add(rid)
                baseline = predictions["baseline"][rid]
                aligned = False
                if rid in compact:
                    source = [[item["reactants_smiles"], item["prior"]] for item in compact[rid]]
                    issue = inspect_alignment(
                        product, candidates, reactions[rid], source, baseline, references[rid]
                    )
                    aligned = issue is None
                    if issue:
                        exclusions[str(rid)] = issue
                for arm, model in models.items():
                    scores, order = score_matrix(matrix, arm, model)
                    repeated, again = score_matrix(matrix, arm, model)
                    row = predictions[arm][rid]
                    expected = int(references[rid][arm + "_reference_rank"]) if aligned else None
                    data = compare_prediction(row, candidates, scores, order, expected)
                    data["repeatable"] = int(
                        np.array_equal(scores, repeated) and np.array_equal(order, again)
                    )
                    update_totals(totals[arm], data)
                    if arm != "baseline":
                        continue
                    ranks["frozen"].append(int(row["reranked_rank"]))
                    ranks["runtime"].append(
                        int(np.where(order == int(row["baseline_rank"]) - 1)[0][0]) + 1
                    )
                    details = score_details(candidates, scores, row)
                    observations["absolute"].extend(item["absolute_error"] for item in details)
                    observations["relative"].extend(
                        item["relative_error"]
                        for item in details
                        if item["relative_error"] is not None
                    )
                    order_diff = not data["matching_full_order"]
                    score_diff = bool(data["scores_outside_tolerance"])
                    if order_diff or score_diff:
                        issues.append(
                            {
                                "reaction_id": rid,
                                "candidate_count": len(candidates),
                                "order_discrepancy": order_diff,
                                "score_discrepancy": score_diff,
                                "compact_compatible": aligned,
                                "summary": data,
                                "frozen_reference_rank": ranks["frozen"][-1],
                                "runtime_reference_rank": ranks["runtime"][-1],
                                "candidates": details,
                            }
                        )
                        candidates_histogram["affected_lists"][str(len(candidates))] += 1
                    for name, diagnostic in diagnostic_scores(matrix, model).items():
                        update_totals(
                            totals[name],
                            compare_prediction(
                                row,
                                candidates,
                                diagnostic,
                                np.argsort(-diagnostic, kind="stable"),
                                expected,
                            ),
                        )
    c.require(
        set(compact) <= seen and all(seen == set(rows) for rows in predictions.values()),
        "AUDIT_MISSING_REACTION",
    )
    c.require(set(exclusions) == set(m3["compact_alignment_exclusions"]), "AUDIT_SCOPE_REGRESSION")
    for arm in c.COLUMNS:
        c.require(
            all(value == m3["arms"][arm][key] for key, value in totals[arm].items()),
            "AUDIT_PARITY_REGRESSION",
        )
    distribution = {
        name: {
            key: float(value)
            for key, value in zip(
                ("p50", "p95", "p99", "max"), np.percentile(values, (50, 95, 99, 100)), strict=True
            )
        }
        for name, values in observations.items()
    }
    summary = {
        "release": c.RELEASE,
        "commit": c.COMMIT,
        "pool": c.POOL,
        "protocol": c.SOURCE_PROTOCOL,
        "seed": c.SEED,
        "runtime": {
            "torch": torch.__version__,
            "numpy": np.__version__,
            "python": platform.python_version(),
        },
        "m3_evidence_sha256": c.digest_file(m3_path),
        "archives": m3["archives"],
        "compact_manifest": {
            "protocol": compact_manifest["protocol_id"],
            "selection": compact_manifest["selection"],
            "sha256": c.fingerprint(compact_manifest),
        },
        "artifacts": {
            "checkpoints": c.CHECKPOINTS,
            "normalizers": c.NORMALIZERS,
            "predictions": c.PREDICTIONS,
            "portable_cache": c.CACHE_SHA,
            "structure": c.STRUCTURE_SHA,
            "freeze": c.FREEZE_SHA,
        },
        "cohorts": {
            "own_covered": len(seen),
            "compact_common": len(compact),
            "compatible_inputs": len(compact) - len(exclusions),
        },
        "arms_and_diagnostics": totals,
        "baseline_discrepancies": {
            "affected_lists": len(issues),
            "lists_with_order_discrepancy": sum(r["order_discrepancy"] for r in issues),
            "lists_with_score_discrepancy": sum(r["score_discrepancy"] for r in issues),
            "overlap_lists": sum(r["score_discrepancy"] and r["order_discrepancy"] for r in issues),
            "affected_list_size_distribution": candidates_histogram["affected_lists"],
            "error_distribution": distribution,
            "metrics_conditional": {
                key: metrics(np.asarray(values)) for key, values in ranks.items()
            },
        },
        "identity_discrepancies": {
            "excluded": len(exclusions),
            "category_counts": Counter(
                group for item in exclusions.values() for group in item["categories"]
            ),
            "missing_reactions": 0,
        },
        "elapsed_seconds": round(perf_counter() - started, 3),
    }
    for name, value in (
        ("m4_validation", summary),
        ("m4_baseline_discrepancies", issues),
        ("m4_identity_discrepancies", exclusions),
    ):
        (out / f"{name}.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--inbox", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--m3", type=Path, required=True)
    options = parser.parse_args()
    audit(options.inbox, options.out, options.m3)

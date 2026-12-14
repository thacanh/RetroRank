import argparse
import csv
import io
import json
import platform
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZipFile

import numpy as np
import torch

from app.benchmark.source import COMPACT, RANKING_MEMBER
from app.benchmark.storage import extract_member, load_manifest, verify_file
from app.ml import contract as c
from app.ml.engine import load_arm, score_matrix


def fields(node: dict) -> dict:
    c.require(node["kind"] == "dict", "PORTABLE_DICTIONARY")
    return {key["value"]: value for key, value in node["items"]}


def read_compact(code: ZipFile) -> tuple[dict, dict, dict]:
    reactions, lists, ranks = {}, {}, {}
    with code.open(COMPACT + "reactions.csv") as file:
        reactions = {
            int(row["reaction_id"]): row
            for row in csv.DictReader(io.TextIOWrapper(file, encoding="utf-8"))
        }
    with code.open(COMPACT + "candidate_pools.jsonl") as file:
        for line in file:
            value = json.loads(line)
            if value["pool"] == "historical_cap10":
                lists[value["reaction_id"]] = value["candidates"]
    with code.open(RANKING_MEMBER) as file:
        for row in csv.DictReader(io.TextIOWrapper(file, encoding="utf-8")):
            if row["pool"] == "historical_cap10" and int(row["seed"]) == c.SEED:
                ranks[int(row["reaction_id"])] = row
    c.require(reactions.keys() == lists.keys() == ranks.keys(), "COMPACT_SCOPE")
    return reactions, lists, ranks


def check_models(models: ZipFile, destination: Path) -> None:
    freeze_path = destination / "freeze.json"
    extract_member(models, f"{c.MODEL_ROOT}/freeze.json", freeze_path, c.FREEZE_SHA, 700_000)
    freeze = json.loads(freeze_path.read_bytes())
    c.require(
        freeze["retained_train_test_cache_sha256"] == c.SOURCE_CACHE_SHA
        and freeze["prior_transform"] == "raw"
        and freeze["protocol_id"] == c.SOURCE_PROTOCOL,
        "FREEZE_SCOPE",
    )
    for arm in c.COLUMNS:
        trial = freeze[f"selected_{arm}"]["trials"][str(c.SEED)]
        prefix = f"validation/{arm}/seed_{c.SEED}"
        c.require(
            trial["arm"] == arm
            and trial["seed"] == c.SEED
            and trial["protocol_id"] == c.SOURCE_PROTOCOL
            and trial["prior_transform"] == "raw"
            and trial["config"]["hidden_width"] == 128
            and trial["config"]["dropout"] == c.DROPOUT[arm]
            and trial["checkpoint_sha256"] == "sha256:" + c.CHECKPOINTS[arm]
            and trial["normalizer_sha256"] == "sha256:" + c.NORMALIZERS[arm]
            and trial["checkpoint_relpath"] == prefix + "/best_checkpoint.pt"
            and trial["normalizer_relpath"] == prefix + "/normalizer.npz",
            "MODEL_BINDING",
        )
        extract_member(
            models,
            f"{c.MODEL_ROOT}/{prefix}/best_checkpoint.pt",
            destination / f"{arm}.pt",
            c.CHECKPOINTS[arm],
            16_384,
        )
        extract_member(
            models,
            f"{c.MODEL_ROOT}/{prefix}/normalizer.npz",
            destination / f"{arm}.npz",
            c.NORMALIZERS[arm],
            4096,
        )
    freeze_path.unlink()


def frozen_predictions(predictions: ZipFile, destination: Path) -> dict:
    result = {}
    for arm, checksum in c.PREDICTIONS.items():
        target = destination / f"{arm}.csv"
        source = (
            f"predictions_and_statistics/primary/historical/predictions/{arm}_seed_{c.SEED}.csv"
        )
        extract_member(predictions, source, target, checksum, 6_000_000)
        with target.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        result[arm] = {int(row["reaction_id"]): row for row in rows}
        c.require(len(result[arm]) == len(rows), "FROZEN_PREDICTION_DUPLICATE")
        target.unlink()
    return result


def frozen_features(features: ZipFile, destination: Path):
    structure = destination / "source.structure.json"
    vector = destination / "source.npz"
    extract_member(
        features, c.HISTORICAL + ".structure.json", structure, c.STRUCTURE_SHA, 130_000_000
    )
    extract_member(features, c.HISTORICAL + ".npz", vector, c.CACHE_SHA, 6_000_000)
    with structure.open(encoding="utf-8") as file:
        document = fields(json.load(file))
    c.require(
        document["schema_version"]["value"] == 1
        and document["feature_mode"]["value"] == "3d+prior",
        "PORTABLE_VERSION",
    )
    payload = fields(document["payload"])
    groups = [payload[key]["items"] for key in ("eval_pwc", "eval_metadata", "eval_features")]
    del payload, document
    with np.load(vector, allow_pickle=False) as data:
        c.require(len(data.files) == 1, "PORTABLE_ARRAY")
        name = data.files[0]
        flat = data[name]
    structure.unlink()
    vector.unlink()
    for product, metadata, entry in zip(*groups, strict=True):
        meta = fields(metadata)
        rid = meta["reaction_id"]["value"]
        c.require(
            meta["source_split"]["value"] == "test"
            and entry["kind"] == "array"
            and entry["name"] == name,
            "PORTABLE_SCOPE",
        )
        first, candidates = product["items"]
        ordered = [
            [fields(item)["smiles"]["value"], fields(item)["prior"]["value"]]
            for item in candidates["items"]
        ]
        n = len(ordered)
        start, size = entry["start"], entry["size"]
        c.require(
            1 <= n <= 10
            and entry["shape"] == [n, 7]
            and size == n * 7
            and 0 <= start <= len(flat) - size,
            "PORTABLE_SHAPE",
        )
        matrix = flat[start : start + size].reshape(n, 7)
        c.require(
            n == meta["candidate_count"]["value"]
            and np.array_equal(
                matrix[:, 0], np.asarray([pair[1] for pair in ordered], dtype=np.float32)
            ),
            "PORTABLE_PRIOR_ORDER",
        )
        yield rid, first["value"], ordered, matrix


def compare_prediction(row, input_candidates, scores, order, expected_ref):
    c.require(
        len(input_candidates) == int(row["candidate_count"])
        and [c.identity(value[0]) for value in input_candidates]
        == [c.identity(value) for value in json.loads(row["baseline_candidates_json"])],
        "FROZEN_LIST_ALIGNMENT",
    )
    frozen_order = [c.identity(value) for value in json.loads(row["reranked_candidates_json"])]
    predicted_order = [c.identity(input_candidates[i][0]) for i in order]
    frozen = np.asarray(json.loads(row["reranked_scores_json"]), dtype=np.float64)
    by_identity = dict(zip(frozen_order, frozen, strict=True))
    c.require(
        len(by_identity) == len(input_candidates)
        and set(by_identity) == set(predicted_order)
        and np.isfinite(frozen).all(),
        "FROZEN_SCORES_SCHEMA",
    )
    expected = np.asarray([by_identity[key] for key in predicted_order])
    errors = np.abs(expected - scores[order])
    # Tám epsilon float32 tại thang score ghi nhận sai khác giữa các kernel CPU.
    bound = 8 * np.finfo(np.float32).eps * np.maximum(1, np.abs(expected))
    baseline_rank = int(row["baseline_rank"])
    reference = c.identity(input_candidates[baseline_rank - 1][0])
    c.require(
        1 <= baseline_rank <= len(input_candidates)
        and frozen_order[int(row["reranked_rank"]) - 1] == reference,
        "FROZEN_REFERENCE_IDENTITY",
    )
    reference_rank = predicted_order.index(reference) + 1
    discordant = sum(a != b for a, b in zip(predicted_order, frozen_order, strict=True))
    inversions = tied_inversions = near_tied_inversions = 0
    if discordant:
        frozen_positions = {key: i for i, key in enumerate(frozen_order)}
        ordered_scores = scores[order]
        for first, left in enumerate(predicted_order):
            for second in range(first + 1, len(predicted_order)):
                right = predicted_order[second]
                if frozen_positions[left] <= frozen_positions[right]:
                    continue
                inversions += 1
                original_gap = abs(expected[first] - expected[second])
                new_gap = abs(ordered_scores[first] - ordered_scores[second])
                tied_inversions += int(original_gap == 0 or new_gap == 0)
                near_tied_inversions += int(original_gap <= bound[first] + bound[second])
    return {
        "matching_full_order": int(discordant == 0),
        "matching_reference_rank": int(reference_rank == int(row["reranked_rank"])),
        "matching_compact_reference": int(reference_rank == expected_ref)
        if expected_ref is not None
        else 0,
        "score_count": len(errors),
        "scores_outside_tolerance": int(np.sum(errors > bound)),
        "max_absolute_score_discrepancy": float(errors.max()),
        "exact_score_ties": int(np.sum(np.diff(scores[order]) == 0)),
        "frozen_exact_score_ties": int(np.sum(np.diff(frozen) == 0)),
        "discordant_rank_positions": discordant,
        "order_inversions": inversions,
        "inversions_exact_tie_in_either_source": tied_inversions,
        "inversions_frozen_gap_within_score_tolerance": near_tied_inversions,
    }


def prepare(inbox: Path, store: Path, evidence_path: Path):
    torch.set_num_threads(1)
    started = perf_counter()
    registry = load_manifest(c.RELEASE)
    required = {"research-code", "frozen-results", "ranker-features", "selected-models"}
    archive_paths = {}
    for asset in registry.assets:
        if asset.id in required:
            path = inbox / asset.filename
            verify_file(path, asset)
            archive_paths[asset.id] = path
            print(f"VERIFIED {asset.id}", flush=True)
    evidence = {
        "release": c.RELEASE,
        "git_commit": c.COMMIT,
        "pool": c.POOL,
        "protocol": c.PROTOCOL,
        "source_protocol": c.SOURCE_PROTOCOL,
        "seed": c.SEED,
        "source_cache_sha256": c.SOURCE_CACHE_SHA,
        "portable_npz_sha256": c.CACHE_SHA,
        "structure_sha256": c.STRUCTURE_SHA,
        "freeze_sha256": c.FREEZE_SHA,
        "feature_names": c.FEATURE_NAMES,
        "runtime": {
            "python": platform.python_version(),
            "platform": platform.system(),
            "torch": torch.__version__,
            "numpy": np.__version__,
        },
        "score_tolerance": "8 * float32 epsilon * max(1, abs(frozen score))",
        "archives": {asset.id: asset.sha256 for asset in registry.assets if asset.id in required},
    }
    store.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=store) as staging:
        temp = Path(staging)
        with ZipFile(archive_paths["selected-models"]) as models:
            check_models(models, temp)
        with ZipFile(archive_paths["frozen-results"]) as pred:
            predictions = frozen_predictions(pred, temp)
        with ZipFile(archive_paths["research-code"]) as code:
            reactions, lists, ranks = read_compact(code)
        compiled = {arm: load_arm(temp, arm) for arm in c.COLUMNS}
        index, matrices, seen = {}, [], set()
        offset = 0
        exclusions = {}
        totals = {arm: defaultdict(int) for arm in c.COLUMNS}
        with ZipFile(archive_paths["ranker-features"]) as features:
            for rid, product, candidates, matrix in frozen_features(features, temp):
                c.require(
                    rid not in seen and all(rid in arm for arm in predictions.values()),
                    "PREDICTION_SCOPE_MISMATCH",
                )
                seen.add(rid)
                aligned = False
                if rid in reactions:
                    compact = [[item["reactants_smiles"], item["prior"]] for item in lists[rid]]
                    checks = {
                        "product": product == reactions[rid]["canonical_product"],
                        "candidate_order": [c.identity(x[0]) for x in candidates]
                        == [c.identity(x[0]) for x in compact],
                        "prior": [x[1] for x in candidates] == [x[1] for x in compact],
                    }
                    aligned = all(checks.values())
                    if aligned:
                        index[str(rid)] = {
                            "product": product,
                            "candidate_fingerprint": c.fingerprint(compact),
                            "offset": offset,
                            "length": len(matrix),
                        }
                        matrices.append(matrix)
                        offset += len(matrix)
                    else:
                        exclusions[str(rid)] = [key for key, ok in checks.items() if not ok]
                for arm, model in compiled.items():
                    row = predictions[arm][rid]
                    scores, order = score_matrix(matrix, arm, model)
                    second, again = score_matrix(matrix, arm, model)
                    ref = int(ranks[rid][arm + "_reference_rank"]) if aligned else None
                    data = compare_prediction(row, candidates, scores, order, ref)
                    for key, value in data.items():
                        totals[arm][key] = (
                            max(totals[arm][key], value)
                            if key.startswith("max_")
                            else totals[arm][key] + value
                        )
                    totals[arm]["repeatable"] += int(
                        np.array_equal(scores, second) and np.array_equal(order, again)
                    )
        c.require(
            all(seen == set(rows) for rows in predictions.values())
            and set(reactions) <= seen
            and len(index) + len(exclusions) == len(reactions)
            and index,
            "COHORT_VISIBILITY",
        )
        evidence.update(
            compared_own_covered=len(seen),
            compact_total=len(reactions),
            compared_common_covered=len(index),
            candidate_rows_common=offset,
            compact_alignment_exclusions=exclusions,
        )
        evidence["arms"] = {}
        for arm, summary in totals.items():
            evidence["arms"][arm] = {
                **summary,
                "checkpoint_sha256": c.CHECKPOINTS[arm],
                "normalizer_sha256": c.NORMALIZERS[arm],
                "prediction_csv_sha256": c.PREDICTIONS[arm],
                "columns": c.COLUMNS[arm],
                "input_dim": len(c.COLUMNS[arm]),
                "pass": summary["matching_reference_rank"]
                == summary["matching_full_order"]
                == summary["repeatable"]
                == len(seen)
                and summary["matching_compact_reference"] == len(index)
                and summary["scores_outside_tolerance"] == 0,
            }
        evidence["elapsed_seconds"] = round(perf_counter() - started, 3)
        c.require(evidence_path.parent.is_dir(), "EVIDENCE_DIRECTORY")
        if not any(value["pass"] for value in evidence["arms"].values()):
            evidence_path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
            raise c.VerificationError("CHECKPOINT_PARITY")
        (temp / "index.json").write_bytes(c.canonical_bytes(index))
        np.save(
            temp / "features.npy",
            np.asarray(np.concatenate(matrices), dtype="<f4"),
            allow_pickle=False,
        )
        evidence["index_sha256"] = c.digest_file(temp / "index.json")
        evidence["features_sha256"] = c.digest_file(temp / "features.npy")
        # Publish manifest cuối cùng sau khi cả hai dạng dữ liệu đã được kiểm.
        final = store / c.BUNDLE
        final.mkdir(exist_ok=True)
        for file in temp.iterdir():
            file.replace(final / file.name)
        (final / ".evidence.tmp").write_bytes(c.canonical_bytes(evidence))
        (final / ".evidence.tmp").replace(final / "evidence.json")
        evidence_path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    summary = {key: value for key, value in evidence.items() if key != "compact_alignment_exclusions"}
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--inbox", type=Path, required=True)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    options = parser.parse_args()
    prepare(options.inbox, options.store, options.evidence)

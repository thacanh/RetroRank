import json
from collections import Counter

from app.ml import contract as c


def identities(values):
    return [c.identity(value) for value in values]


def inspect_alignment(product, candidates, reaction, compact, frozen, ranks):
    cached, exported = identities(x[0] for x in candidates), identities(x[0] for x in compact)
    frozen_ids = identities(json.loads(frozen["baseline_candidates_json"]))
    left, right = Counter(cached), Counter(exported)
    groups = []
    if product != reaction["canonical_product"]:
        groups.append("product_identity")
    if cached != exported:
        groups.append("candidate_order" if left == right else "candidate_membership")
    if len(cached) != len(exported):
        groups.append("candidate_count")
    if len(left) != len(cached) or len(right) != len(exported):
        groups.append("ambiguous_duplicates")
    export_positions = {item: idx for idx, item in enumerate(exported)}
    if any(
        candidates[i][1] != compact[export_positions[value]][1]
        for i, value in enumerate(cached)
        if value in export_positions and left[value] == right[value] == 1
    ):
        groups.append("prior_by_identity")
    if [x[1] for x in candidates] != [x[1] for x in compact]:
        groups.append("prior_sequence")
    c.require(cached == frozen_ids, "FROZEN_LIST_ALIGNMENT")
    frozen_ref = cached[int(frozen["baseline_rank"]) - 1]
    compact_ref = exported[int(ranks["prior_reference_rank"]) - 1]
    if frozen_ref != compact_ref:
        groups.append("reference_identity")
    if not groups:
        return None
    return {
        "categories": groups,
        "cache_product_sha256": c.fingerprint(product),
        "compact_product_sha256": c.fingerprint(reaction["canonical_product"]),
        "cache_order_sha256": [c.fingerprint(x) for x in cached],
        "compact_order_sha256": [c.fingerprint(x) for x in exported],
        "cache_only": [c.fingerprint(x) for x in (left - right).elements()],
        "compact_only": [c.fingerprint(x) for x in (right - left).elements()],
        "cache_reference_sha256": c.fingerprint(frozen_ref),
        "compact_reference_sha256": c.fingerprint(compact_ref),
        "cache_prior_reference_rank": int(frozen["baseline_rank"]),
        "compact_prior_reference_rank": int(ranks["prior_reference_rank"]),
        "compact_baseline_reference_rank": int(ranks["baseline_reference_rank"]),
        "compact_augmented_reference_rank": int(ranks["augmented_reference_rank"]),
    }

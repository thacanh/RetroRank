import csv
import io
from typing import Literal

from fastapi import Response
from fastapi.responses import JSONResponse

from app.benchmark.router import spreadsheet_safe
from app.jobs import inspection
from app.jobs.schemas import ResultView
from app.ml import contract as c


def encode_result(
    result: ResultView, format: Literal["csv", "json"], include_features: bool
) -> Response:
    job_id = result.job.id
    headers = {"Content-Disposition": f'attachment; filename="retrorank-{job_id}.{format}"'}
    feature_rows = (
        {
            (row.model_id, row.prior_rank): row
            for run in result.runs
            for row in inspection.feature_rows(result, run)
        }
        if include_features
        else {}
    )
    if format == "json":
        if include_features:
            return JSONResponse(
                {
                    **result.model_dump(mode="json"),
                    "frozen_features": [
                        row.model_dump(mode="json") for row in feature_rows.values()
                    ],
                },
                headers=headers,
            )
        return Response(result.model_dump_json(), media_type="application/json", headers=headers)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        (
            "job_id",
            "origin",
            "release",
            "protocol",
            "reaction_id",
            "pool",
            "model_id",
            "arm",
            "seed",
            "inferred_at",
            "checkpoint_sha256",
            "normalizer_sha256",
            "portable_cache_sha256",
            "bundle_sha256",
            "prior_rank",
            "reactants_smiles",
            "prior",
            "rank",
            "raw_model_score",
            "rank_change",
            "reference_rank",
            "frozen_reference_rank",
            "source_protocol",
            "git_commit",
            "scoring_ms",
            "frozen_prior_reference_rank",
            "frozen_baseline_reference_rank",
            "frozen_augmented_reference_rank",
            "reference_rank_agreement",
            *(
                [
                    "feature_schema",
                    *[
                        f"{name}_{kind}"
                        for name in c.FEATURE_NAMES
                        for kind in ("raw", "normalized")
                    ],
                ]
                if include_features
                else []
            ),
        )
    )
    for run in result.runs:
        job = result.job
        row = [
            job.id,
            result.origin,
            job.release,
            job.configuration.protocol_id,
            job.reaction_id,
            job.pool,
            run.model_id,
            run.arm,
            job.configuration.seed,
            run.created_at.isoformat(),
            *[
                run.provenance[key]
                for key in (
                    "checkpoint_sha256",
                    "normalizer_sha256",
                    "portable_cache_sha256",
                    "bundle_sha256",
                )
            ],
        ]
        for candidate in run.rankings:
            context = result.benchmark
            feature_row = feature_rows.get((run.model_id, candidate.prior_rank))
            extras = []
            if feature_row:
                values = {item.name: (item.raw, item.normalized) for item in feature_row.features}
                extras = [
                    feature_row.feature_schema,
                    *(val for name in c.FEATURE_NAMES for val in values.get(name, (None, None))),
                ]
            writer.writerow(
                [
                    spreadsheet_safe(value)
                    for value in [
                        *row,
                        candidate.prior_rank,
                        candidate.reactants_smiles,
                        candidate.prior,
                        candidate.rank,
                        candidate.score,
                        candidate.rank_change,
                        run.reference_rank,
                        run.frozen_reference_rank,
                        run.provenance.get("source_protocol"),
                        run.provenance.get("git_commit"),
                        run.runtime_ms,
                        context.prior_reference_rank if context else None,
                        context.baseline_reference_rank if context else None,
                        context.augmented_reference_rank if context else None,
                        run.reference_rank == run.frozen_reference_rank
                        if None not in (run.reference_rank, run.frozen_reference_rank)
                        else None,
                        *extras,
                    ]
                ]
            )
    return Response(output.getvalue(), media_type="text/csv", headers=headers)

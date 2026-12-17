from collections import Counter
import json
from hashlib import file_digest
from http.server import BaseHTTPRequestHandler, HTTPServer
from math import isfinite
from pathlib import Path
from threading import Lock

from aizynthfinder.chem import TreeMolecule
from aizynthfinder.context.config import Configuration
from rdkit import Chem
from rdkit.Chem import rdMolDescriptors

from live_targets import GENERATOR_VERSION, MODEL_SHA256, SEARCH_CONFIG, TEMPLATES_SHA256
from reranker import LiveReranker

MAX_BODY_BYTES = 8192
MAX_CANDIDATES = SEARCH_CONFIG["max_candidates"]


def checked_asset(root: Path, name: str, checksum: str) -> str:
    path = root / name
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != checksum:
            raise RuntimeError("Invalid model asset checksum")
    return str(path)


def load_policy(root: Path):
    model = checked_asset(root, "uspto_model.onnx", MODEL_SHA256)
    templates = checked_asset(root, "uspto_templates.csv.gz", TEMPLATES_SHA256)
    config = Configuration.from_dict({"expansion": {"uspto": [model, templates]}})
    config.expansion_policy.select("uspto")
    return config.expansion_policy


def parse_product(smiles: str) -> tuple[str, str] | None:
    text = smiles.strip()
    if not (1 <= len(text) <= 1024) or not text.isascii() or any(ch.isspace() for ch in text):
        return None
    mol = Chem.MolFromSmiles(text)
    if mol is None or mol.GetNumAtoms() == 0:
        return None
    canonical = Chem.MolToSmiles(mol, isomericSmiles=True)
    if not (1 <= len(canonical) <= 1024):
        return None
    formula = rdMolDescriptors.CalcMolFormula(mol)
    return canonical, formula


class Predictor:
    def __init__(self, policy, reranker: LiveReranker):
        self.policy = policy
        self.reranker = reranker
        self._lock = Lock()
        self.expand_calls = 0

    def predict(self, canonical: str, formula: str | None = None) -> dict:
        with self._lock:
            self.expand_calls += 1
            product = TreeMolecule(parent=None, transform=0, smiles=canonical)
            self.policy.reset_cache()
            actions, priors = self.policy.get_actions([product])
        if formula is None:
            mol = Chem.MolFromSmiles(canonical)
            formula = rdMolDescriptors.CalcMolFormula(mol) if mol is not None else None
        product_counts = Counter(part for part in canonical.split(".") if part)
        scores: dict[tuple[str, ...], float] = {}
        for action, prior in zip(actions, priors, strict=True):
            score = float(prior)
            if not isfinite(score) or score <= 0.0:
                continue
            try:
                outcomes = action.reactants
            except Exception:
                continue
            for outcome in outcomes:
                if not outcome:
                    continue
                try:
                    fragments: list[str] = []
                    valid = True
                    for item in outcome:
                        if item.rd_mol is None or item.rd_mol.GetNumAtoms() == 0:
                            valid = False
                            break
                        part_smiles = Chem.MolToSmiles(item.rd_mol, isomericSmiles=True)
                        if not part_smiles:
                            valid = False
                            break
                        fragments.extend(part for part in part_smiles.split(".") if part)
                    if not valid or not fragments:
                        continue
                except Exception:
                    continue
                precursors = tuple(sorted(fragments))
                # Bỏ phương án suy biến chứa nguyên tập phân tử đích ban đầu.
                if product_counts <= Counter(precursors):
                    continue
                scores[precursors] = max(score, scores.get(precursors, score))
        ordered = sorted(scores.items(), key=lambda candidate: (-candidate[1], candidate[0]))[:MAX_CANDIDATES]
        candidate_inputs = [(list(precursors), score) for precursors, score in ordered]
        with self._lock:
            rerank_out = self.reranker.rerank(canonical, candidate_inputs)
        meta = self.reranker.metadata()
        return {
            "product_smiles": canonical,
            "molecular_formula": formula,
            "model_sha256": MODEL_SHA256,
            "templates_sha256": TEMPLATES_SHA256,
            "generator_version": GENERATOR_VERSION,
            "rerank_bundle": meta["rerank_bundle"],
            "rerank_seed": meta["rerank_seed"],
            "rerank_version": meta["rerank_version"],
            "baseline_checkpoint_sha256": meta["baseline_checkpoint_sha256"],
            "augmented_checkpoint_sha256": meta["augmented_checkpoint_sha256"],
            "rerank_ms": rerank_out.rerank_ms,
            "candidates": [
                {
                    "precursors": list(precursors),
                    "policy_score": score,
                    "baseline_rank": rank.baseline_rank,
                    "baseline_score": rank.baseline_score,
                    "augmented_rank": rank.augmented_rank,
                    "augmented_score": rank.augmented_score,
                }
                for (precursors, score), rank in zip(ordered, rerank_out.ranks, strict=True)
            ],
        }


def serve():
    predictor = Predictor(
        load_policy(Path("/models")),
        LiveReranker(Path("/checkpoints"), Path("/models/unimol")),
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            if self.path == "/healthz":
                meta = predictor.reranker.metadata()
                return self.send_json(
                    200,
                    {
                        "status": "ready",
                        "model_sha256": MODEL_SHA256,
                        "rerank_bundle": meta["rerank_bundle"],
                        "rerank_version": meta["rerank_version"],
                        "expand_calls": predictor.expand_calls,
                    },
                )
            return self.send_json(404, {"error": "NOT_FOUND"})

        def do_POST(self):
            if self.path != "/v1/expand":
                return self.send_json(404, {"error": "NOT_FOUND"})
            raw_length = self.headers.get("Content-Length")
            try:
                length = int(raw_length) if raw_length is not None else -1
            except ValueError:
                return self.send_json(400, {"error": "INVALID_CONTENT_LENGTH"})
            if length <= 0 or length > MAX_BODY_BYTES:
                return self.send_json(413 if length > MAX_BODY_BYTES else 400, {"error": "INVALID_BODY_SIZE"})
            try:
                payload = json.loads(self.rfile.read(length))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return self.send_json(400, {"error": "INVALID_JSON"})
            if not isinstance(payload, dict) or not isinstance(payload.get("smiles"), str):
                return self.send_json(400, {"error": "INVALID_REQUEST"})
            parsed = parse_product(payload["smiles"])
            if parsed is None:
                return self.send_json(422, {"error": "INVALID_SMILES"})
            canonical, formula = parsed
            return self.send_json(200, predictor.predict(canonical, formula))

        def send_json(self, status: int, value: dict):
            data = json.dumps(value, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    HTTPServer(("0.0.0.0", 8090), Handler).serve_forever()


if __name__ == "__main__":
    serve()

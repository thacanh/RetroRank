# Bo ma hoa Uni-Mol v1 (mol_pre_no_h_220816) chay offline, rut gon tu unimol_tools 0.1.3 (MIT, DP Technology).
from hashlib import file_digest
from pathlib import Path
from typing import Optional

import numpy as np
import torch
import torch.nn.functional as F
from rdkit import Chem, RDLogger
from rdkit.Chem import AllChem
from scipy.spatial import distance_matrix
from torch import Tensor, nn

RDLogger.DisableLog("rdApp.*")

UNIMOL_DICT_SHA256 = "94135cb9a9198f988de684cb61e2c372882a3bd59b8320effbae704c38057127"
UNIMOL_WEIGHTS_SHA256 = "da27196af09a8c6d089e10b7764b6a716bcc33da227fc118f5b45b0e484585e9"


class Dictionary:
    def __init__(self, bos="[CLS]", pad="[PAD]", eos="[SEP]", unk="[UNK]"):
        self.bos_word, self.unk_word, self.pad_word, self.eos_word = bos, unk, pad, eos
        self.symbols: list[str] = []
        self.indices: dict[str, int] = {}

    def __len__(self) -> int:
        return len(self.symbols)

    def index(self, sym: str) -> int:
        return self.indices.get(sym, self.indices[self.unk_word])

    def add_symbol(self, word: str) -> int:
        if word in self.indices:
            return self.indices[word]
        idx = len(self.symbols)
        self.indices[word] = idx
        self.symbols.append(word)
        return idx

    def bos(self) -> int:
        return self.index(self.bos_word)

    def pad(self) -> int:
        return self.index(self.pad_word)

    def eos(self) -> int:
        return self.index(self.eos_word)

    @classmethod
    def load(cls, path: Path) -> "Dictionary":
        dictionary = cls()
        for line in path.read_text(encoding="utf-8").splitlines():
            word = line.rstrip().rsplit(" ", 1)[0]
            if word:
                dictionary.add_symbol(word)
        dictionary.add_symbol("[MASK]")
        return dictionary


def _gaussian(x: Tensor, mean: Tensor, std: Tensor) -> Tensor:
    a = (2.0 * 3.14159) ** 0.5
    return torch.exp(-0.5 * (((x - mean) / std) ** 2)) / (a * std)


class _NonLinearHead(nn.Module):
    def __init__(self, input_dim: int, out_dim: int):
        super().__init__()
        self.linear1 = nn.Linear(input_dim, input_dim)
        self.linear2 = nn.Linear(input_dim, out_dim)

    def forward(self, x: Tensor) -> Tensor:
        return self.linear2(F.gelu(self.linear1(x)))


class _GaussianLayer(nn.Module):
    def __init__(self, kernels: int, edge_types: int):
        super().__init__()
        self.K = kernels
        self.means = nn.Embedding(1, kernels)
        self.stds = nn.Embedding(1, kernels)
        self.mul = nn.Embedding(edge_types, 1)
        self.bias = nn.Embedding(edge_types, 1)

    def forward(self, x: Tensor, edge_type: Tensor) -> Tensor:
        mul = self.mul(edge_type).type_as(x)
        bias = self.bias(edge_type).type_as(x)
        x = (mul * x.unsqueeze(-1) + bias).expand(-1, -1, -1, self.K)
        mean = self.means.weight.float().view(-1)
        std = self.stds.weight.float().view(-1).abs() + 1e-5
        return _gaussian(x.float(), mean, std).type_as(self.means.weight)


class _SelfMultiheadAttention(nn.Module):
    def __init__(self, embed_dim: int, num_heads: int):
        super().__init__()
        self.embed_dim = embed_dim
        self.num_heads = num_heads
        self.head_dim = embed_dim // num_heads
        self.scaling = self.head_dim**-0.5
        self.in_proj = nn.Linear(embed_dim, embed_dim * 3, bias=True)
        self.out_proj = nn.Linear(embed_dim, embed_dim, bias=True)

    def forward(
        self,
        query: Tensor,
        key_padding_mask: Optional[Tensor] = None,
        attn_bias: Optional[Tensor] = None,
    ) -> tuple[Tensor, Tensor]:
        bsz, tgt_len, embed_dim = query.size()
        q, k, v = self.in_proj(query).chunk(3, dim=-1)
        q = (
            q.view(bsz, tgt_len, self.num_heads, self.head_dim)
            .transpose(1, 2)
            .contiguous()
            .view(bsz * self.num_heads, -1, self.head_dim)
            * self.scaling
        )
        k = (
            k.view(bsz, -1, self.num_heads, self.head_dim)
            .transpose(1, 2)
            .contiguous()
            .view(bsz * self.num_heads, -1, self.head_dim)
        )
        v = (
            v.view(bsz, -1, self.num_heads, self.head_dim)
            .transpose(1, 2)
            .contiguous()
            .view(bsz * self.num_heads, -1, self.head_dim)
        )
        src_len = k.size(1)
        attn_weights = torch.bmm(q, k.transpose(1, 2))
        if key_padding_mask is not None:
            attn_weights = attn_weights.view(bsz, self.num_heads, tgt_len, src_len)
            attn_weights.masked_fill_(
                key_padding_mask.unsqueeze(1).unsqueeze(2).to(torch.bool), float("-inf")
            )
            attn_weights = attn_weights.view(bsz * self.num_heads, tgt_len, src_len)
        if attn_bias is not None:
            attn_weights = attn_weights + attn_bias
        attn = F.softmax(attn_weights, dim=-1)
        out = torch.bmm(attn, v)
        out = (
            out.view(bsz, self.num_heads, tgt_len, self.head_dim)
            .transpose(1, 2)
            .contiguous()
            .view(bsz, tgt_len, embed_dim)
        )
        return self.out_proj(out), attn_weights


class _EncoderLayer(nn.Module):
    def __init__(self, embed_dim: int, ffn_embed_dim: int, attention_heads: int):
        super().__init__()
        self.self_attn = _SelfMultiheadAttention(embed_dim, attention_heads)
        self.self_attn_layer_norm = nn.LayerNorm(embed_dim)
        self.fc1 = nn.Linear(embed_dim, ffn_embed_dim)
        self.fc2 = nn.Linear(ffn_embed_dim, embed_dim)
        self.final_layer_norm = nn.LayerNorm(embed_dim)

    def forward(
        self, x: Tensor, attn_bias: Tensor, padding_mask: Optional[Tensor]
    ) -> tuple[Tensor, Tensor]:
        residual = x
        x = self.self_attn_layer_norm(x)
        x, attn_weights = self.self_attn(x, key_padding_mask=padding_mask, attn_bias=attn_bias)
        x = residual + x
        residual = x
        x = self.final_layer_norm(x)
        x = self.fc2(F.gelu(self.fc1(x)))
        return residual + x, attn_weights


class _TransformerEncoderWithPair(nn.Module):
    def __init__(self, layers: int = 15, embed_dim: int = 512, ffn_dim: int = 2048, heads: int = 64):
        super().__init__()
        self.emb_layer_norm = nn.LayerNorm(embed_dim)
        self.final_layer_norm = nn.LayerNorm(embed_dim)
        self.layers = nn.ModuleList(
            [_EncoderLayer(embed_dim, ffn_dim, heads) for _ in range(layers)]
        )

    def forward(self, emb: Tensor, attn_mask: Tensor, padding_mask: Optional[Tensor]) -> Tensor:
        seq_len = emb.size(1)
        x = self.emb_layer_norm(emb)
        if padding_mask is not None:
            x = x * (1.0 - padding_mask.unsqueeze(-1).type_as(x))
            attn_mask = attn_mask.view(x.size(0), -1, seq_len, seq_len)
            attn_mask = attn_mask.masked_fill(
                padding_mask.unsqueeze(1).unsqueeze(2).to(torch.bool), float("-inf")
            )
            attn_mask = attn_mask.view(-1, seq_len, seq_len)
            padding_mask = None
        for layer in self.layers:
            x, attn_mask = layer(x, attn_bias=attn_mask, padding_mask=padding_mask)
        return self.final_layer_norm(x)


class _UniMolBackbone(nn.Module):
    def __init__(self, vocab_size: int, padding_idx: int):
        super().__init__()
        self.padding_idx = padding_idx
        self.embed_tokens = nn.Embedding(vocab_size, 512, padding_idx)
        self.encoder = _TransformerEncoderWithPair(layers=15, embed_dim=512, ffn_dim=2048, heads=64)
        self.gbf = _GaussianLayer(128, vocab_size * vocab_size)
        self.gbf_proj = _NonLinearHead(128, 64)

    def forward(
        self, src_tokens: Tensor, src_distance: Tensor, src_edge_type: Tensor
    ) -> Tensor:
        padding_mask = src_tokens.eq(self.padding_idx)
        if not padding_mask.any():
            padding_mask = None
        x = self.embed_tokens(src_tokens)
        n_node = src_distance.size(-1)
        gbf_result = self.gbf_proj(self.gbf(src_distance, src_edge_type))
        attn_bias = gbf_result.permute(0, 3, 1, 2).contiguous().view(-1, n_node, n_node)
        return self.encoder(x, attn_mask=attn_bias, padding_mask=padding_mask)


def _checked_file(path: Path, expected_sha256: str) -> Path:
    with path.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != expected_sha256:
            raise RuntimeError(f"Invalid Uni-Mol asset checksum: {path.name}")
    return path


def _smiles_to_coords_no_h(smiles: str, seed: int = 42) -> tuple[list[str], np.ndarray]:
    # Tao toa do 3D bang RDKit (seed co dinh) va toi uu MMFF94; fallback 2D hoac 0 neu that bai.
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError(f"Invalid SMILES for Uni-Mol: {smiles}")
    mol = AllChem.AddHs(mol)
    atoms = [atom.GetSymbol() for atom in mol.GetAtoms()]
    if not atoms:
        raise ValueError(f"Empty molecule for Uni-Mol: {smiles}")
    try:
        res = AllChem.EmbedMolecule(mol, randomSeed=seed)
        if res == 0:
            try:
                AllChem.MMFFOptimizeMolecule(mol)
                coordinates = mol.GetConformer().GetPositions().astype(np.float32)
            except Exception:
                coordinates = mol.GetConformer().GetPositions().astype(np.float32)
        else:
            AllChem.Compute2DCoords(mol)
            coordinates = mol.GetConformer().GetPositions().astype(np.float32)
    except Exception:
        coordinates = np.zeros((len(atoms), 3), dtype=np.float32)

    idx = [i for i, atom in enumerate(atoms) if atom != "H"]
    atoms_no_h = [atoms[i] for i in idx]
    coords_no_h = coordinates[idx].astype(np.float32)
    if not atoms_no_h:
        # Phan tu chi co H (vi du [H][H]): giu lai de tranh mang rong.
        return atoms, coordinates.astype(np.float32)
    return atoms_no_h, coords_no_h


def _coords_to_inputs(
    atoms: list[str],
    coordinates: np.ndarray,
    dictionary: Dictionary,
    max_atoms: int = 256,
    seed: int = 42,
) -> dict[str, np.ndarray]:
    if len(atoms) > max_atoms:
        rng = np.random.default_rng(seed)
        pick = rng.choice(len(atoms), max_atoms, replace=False)
        atoms = [atoms[i] for i in pick]
        coordinates = coordinates[pick]
    src_tokens = np.array(
        [dictionary.bos()] + [dictionary.index(atom) for atom in atoms] + [dictionary.eos()],
        dtype=np.int64,
    )
    centered = coordinates - coordinates.mean(axis=0)
    src_coord = np.concatenate(
        [np.zeros((1, 3), dtype=np.float32), centered, np.zeros((1, 3), dtype=np.float32)],
        axis=0,
    )
    src_distance = distance_matrix(src_coord, src_coord).astype(np.float32)
    src_edge_type = (
        src_tokens.reshape(-1, 1) * len(dictionary) + src_tokens.reshape(1, -1)
    ).astype(np.int64)
    return {
        "src_tokens": src_tokens,
        "src_distance": src_distance,
        "src_edge_type": src_edge_type,
        "n_atoms": len(atoms),
    }


def _pad_1d(values: list[Tensor], pad_idx: int) -> Tensor:
    size = max(v.size(0) for v in values)
    out = values[0].new_full((len(values), size), pad_idx)
    for i, value in enumerate(values):
        out[i, : value.size(0)] = value
    return out


def _pad_2d(values: list[Tensor], pad_idx: float) -> Tensor:
    size = max(v.size(0) for v in values)
    out = values[0].new_full((len(values), size, size), pad_idx)
    for i, value in enumerate(values):
        n = value.size(0)
        out[i, :n, :n] = value
    return out


class UniMolEncoder:
    def __init__(self, weights_dir: Path, seed: int = 42):
        dict_path = _checked_file(weights_dir / "mol.dict.txt", UNIMOL_DICT_SHA256)
        weights_path = _checked_file(
            weights_dir / "mol_pre_no_h_220816.pt", UNIMOL_WEIGHTS_SHA256
        )
        self.seed = seed
        self.dictionary = Dictionary.load(dict_path)
        self.model = _UniMolBackbone(len(self.dictionary), self.dictionary.pad())
        raw = torch.load(weights_path, map_location="cpu", weights_only=True)
        state = raw["model"] if isinstance(raw, dict) and "model" in raw else raw
        missing, _ = self.model.load_state_dict(state, strict=False)
        if missing:
            raise RuntimeError(f"Missing Uni-Mol encoder weights: {missing}")
        self.model.eval()

    def encode_batch(self, smiles_list: list[str]) -> list[np.ndarray]:
        if not smiles_list:
            return []
        unique: list[str] = []
        seen: dict[str, int] = {}
        for smiles in smiles_list:
            if smiles not in seen:
                seen[smiles] = len(unique)
                unique.append(smiles)

        prepared = []
        for smiles in unique:
            atoms, coords = _smiles_to_coords_no_h(smiles, seed=self.seed)
            prepared.append(_coords_to_inputs(atoms, coords, self.dictionary, seed=self.seed))

        pad_idx = self.dictionary.pad()
        src_tokens = _pad_1d([torch.from_numpy(item["src_tokens"]) for item in prepared], pad_idx)
        src_distance = _pad_2d(
            [torch.from_numpy(item["src_distance"]) for item in prepared], 0.0
        )
        src_edge_type = _pad_2d(
            [torch.from_numpy(item["src_edge_type"]) for item in prepared], pad_idx
        )

        with torch.inference_mode():
            reps = self.model(src_tokens, src_distance, src_edge_type).numpy()

        unique_reps = [
            reps[i, 1 : 1 + prepared[i]["n_atoms"], :].astype(np.float32, copy=True)
            for i in range(len(unique))
        ]
        return [unique_reps[seen[smiles]] for smiles in smiles_list]

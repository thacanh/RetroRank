from dataclasses import dataclass


@dataclass(frozen=True)
class CatalogCompound:
    name: str
    iupac: str
    smiles: str


CATALOG = {
    "methyl-acetate": CatalogCompound("Methyl acetate", "methyl ethanoate", "COC(C)=O"),
    "ethyl-acetate": CatalogCompound("Ethyl acetate", "ethyl ethanoate", "CCOC(C)=O"),
    "propyl-acetate": CatalogCompound("Propyl acetate", "propyl ethanoate", "CCCOC(C)=O"),
    "butyl-acetate": CatalogCompound("Butyl acetate", "butyl ethanoate", "CCCCOC(C)=O"),
    "isopropyl-acetate": CatalogCompound("Isopropyl acetate", "propan-2-yl ethanoate", "CC(=O)OC(C)C"),
    "isobutyl-acetate": CatalogCompound("Isobutyl acetate", "2-methylpropyl ethanoate", "CC(=O)OCC(C)C"),
    "tert-butyl-acetate": CatalogCompound("Tert-butyl acetate", "2-methylpropan-2-yl ethanoate", "CC(=O)OC(C)(C)C"),
    "methyl-propanoate": CatalogCompound("Methyl propanoate", "methyl propanoate", "CCC(=O)OC"),
    "ethyl-propanoate": CatalogCompound("Ethyl propanoate", "ethyl propanoate", "CCOC(=O)CC"),
    "methyl-butyrate": CatalogCompound("Methyl butyrate", "methyl butanoate", "CCCC(=O)OC"),
    "ethyl-butyrate": CatalogCompound("Ethyl butyrate", "ethyl butanoate", "CCCC(=O)OCC"),
    "methyl-benzoate": CatalogCompound("Methyl benzoate", "methyl benzoate", "COC(=O)c1ccccc1"),
    "ethyl-benzoate": CatalogCompound("Ethyl benzoate", "ethyl benzoate", "CCOC(=O)c1ccccc1"),
    "cyclobutane": CatalogCompound("Cyclobutane", "cyclobutane", "C1CCC1"),
    "aspirin": CatalogCompound("Aspirin", "2-acetyloxybenzoic acid", "CC(=O)Oc1ccccc1C(=O)O"),
    "paracetamol": CatalogCompound("Paracetamol", "n-(4-hydroxyphenyl)acetamide", "CC(=O)Nc1ccc(O)cc1"),
}

MODEL_SHA256 = "bd0a3cb74cd7068de474c8fb789a00a66bc42c75636d66510ccac585ebe928f8"
TEMPLATES_SHA256 = "a4f1945e90cfa195538320833d68aed38f14e2fcc2f8afb5d958bc920edcafbe"

RERANK_BUNDLE = "historical-primary-42"
RERANK_SEED = 42
RERANK_VERSION = "historical-primary-42/unimol-v1-no-h/rerank-v1"
BASELINE_CHECKPOINT_SHA256 = "d8bd5cf1623c68a92048151f2c5be752e1e43c3e6839f96f2c0fe4a1c15f7e7a"
AUGMENTED_CHECKPOINT_SHA256 = "a370bee3b71310d2259be96a210dfcf1819768d3f97764ba721affa91fb56308"
UNIMOL_WEIGHTS_SHA256 = "da27196af09a8c6d089e10b7764b6a716bcc33da227fc118f5b45b0e484585e9"
UNIMOL_DICT_SHA256 = "94135cb9a9198f988de684cb61e2c372882a3bd59b8320effbae704c38057127"

# Moi thay doi anh huong toi danh sach ung vien hoac buoc rerank phai doi phien ban de tao cache key moi.
GENERATOR_VERSION = "aizynthfinder-4.4.1/onnxruntime-1.24.1/expansion-v1"
PREPROCESSING_VERSION = "rdkit-2023.9.6/canonical-isomeric-v1"
SEARCH_CONFIG = {
    "expansion_policy": "uspto",
    "search": "single_step",
    "max_candidates": 10,
    "dedupe": "sorted_precursor_set_max_policy_score",
    "drop_degenerate": True,
    "order": "policy_score_desc_then_smiles",
}

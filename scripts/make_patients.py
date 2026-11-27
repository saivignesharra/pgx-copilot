"""Generate synthetic patients (genotype + meds) for development and evaluation.

Allele weights are rough population frequencies, good enough to produce a realistic
mix of normal and actionable results. Not for any clinical use.
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import db  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "data" / "patients" / "synthetic_patients.json"

ALLELE_WEIGHTS = {
    "CYP2C19": {"*1": 60, "*2": 15, "*3": 2, "*17": 23},
    "CYP2D6": {"*1": 35, "*2": 25, "*4": 18, "*5": 3, "*10": 5, "*41": 9, "*1x2": 3, "*2x2": 2},
    "CYP2C9": {"*1": 80, "*2": 12, "*3": 8},
    "SLCO1B1": {"*1": 70, "*5": 2, "*15": 15, "*14": 13},
    "TPMT": {"*1": 94, "*3A": 4, "*3C": 1, "*2": 1},
    "NUDT15": {"*1": 95, "*2": 2, "*3": 3},
    "DPYD": {"Reference": 94, "c.1129-5923C>G, c.1236G>A (HapB3)": 3,
             "c.2846A>T": 1, "c.1905+1G>A (*2A)": 1, "c.1679T>G (*13)": 1},
}

HLA_B = {"*57:01": 0.06, "*58:01": 0.05, "*15:02": 0.03}

INDICATIONS = {
    "clopidogrel": "CVI ACS PCI",
    "ondansetron": "nausea",
    "azathioprine": "autoimmune",
    "capecitabine": "cancer",
    "phenytoin": "PHT naive",
    "carbamazepine": "CBZ naive",
}

PGX_MEDS = [
    "clopidogrel", "codeine", "tramadol", "simvastatin", "atorvastatin", "rosuvastatin",
    "citalopram", "sertraline", "amitriptyline", "omeprazole", "ondansetron", "metoprolol",
    "azathioprine", "capecitabine", "fluorouracil", "abacavir", "allopurinol",
    "carbamazepine", "phenytoin", "celecoxib", "ibuprofen", "warfarin", "tamoxifen",
]
OTHER_MEDS = ["paracetamol", "metformin", "amlodipine", "ramipril", "levothyroxine",
              "salbutamol", "bisoprolol", "furosemide", "aspirin"]


def pick_diplotype(gene, rng):
    weights = ALLELE_WEIGHTS[gene]
    for _ in range(20):
        a, b = rng.choices(list(weights), weights=weights.values(), k=2)
        row = db.diplotype(gene, f"{a}/{b}")
        if row:
            return row["diplotype"]
    raise ValueError(f"No valid diplotype found for {gene}")


def make_patient(i, rng):
    genotype = {gene: pick_diplotype(gene, rng) for gene in ALLELE_WEIGHTS}
    for allele, freq in HLA_B.items():
        genotype[f"HLA-B {allele}"] = "positive" if rng.random() < freq else "negative"

    meds = rng.sample(PGX_MEDS, rng.randint(1, 3)) + rng.sample(OTHER_MEDS, rng.randint(0, 3))
    return {
        "id": f"SYN-{i:04d}",
        "age": rng.randint(18, 90),
        "sex": rng.choice(["F", "M"]),
        "egfr": rng.choice([95, 80, 65, 50, 35]),
        "genotype": genotype,
        "medications": [{"name": m, "indication": INDICATIONS.get(m)} for m in meds],
    }


def main(n=200, seed=42):
    rng = random.Random(seed)
    patients = [make_patient(i + 1, rng) for i in range(n)]
    OUT.write_text(json.dumps(patients, indent=2))
    print(f"Wrote {n} patients to {OUT.relative_to(OUT.parents[2])}")


if __name__ == "__main__":
    main()

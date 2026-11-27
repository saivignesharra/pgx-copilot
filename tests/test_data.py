import json
from pathlib import Path

import pytest

from engine import db

PATIENTS = Path(__file__).resolve().parent.parent / "data" / "patients" / "synthetic_patients.json"


@pytest.mark.parametrize("gene, diplo, phenotype", [
    ("CYP2C19", "*1/*1", "Normal Metabolizer"),
    ("CYP2C19", "*1/*2", "Intermediate Metabolizer"),
    ("CYP2C19", "*2/*2", "Poor Metabolizer"),
    ("CYP2C19", "*17/*17", "Ultrarapid Metabolizer"),
    ("CYP2D6", "*4/*4", "Poor Metabolizer"),
    ("CYP2D6", "*1/*1x2", "Ultrarapid Metabolizer"),
    ("TPMT", "*3A/*3A", "Poor Metabolizer"),
    ("SLCO1B1", "*5/*5", "Poor Function"),
])
def test_known_phenotypes(gene, diplo, phenotype):
    assert db.diplotype(gene, diplo)["phenotype"] == phenotype


def test_allele_order_does_not_matter():
    assert db.diplotype("CYP2C19", "*2/*1") == db.diplotype("CYP2C19", "*1/*2")


def test_unknown_diplotype_returns_none():
    assert db.diplotype("CYP2C19", "*999/*1") is None


def test_drug_gene_pairs():
    assert db.genes_for_drug("clopidogrel") == ["CYP2C19"]
    assert db.genes_for_drug("Codeine") == ["CYP2D6"]
    assert set(db.genes_for_drug("azathioprine")) == {"TPMT", "NUDT15"}
    assert db.genes_for_drug("paracetamol") == []


def test_clopidogrel_poor_metabolizer_avoids_drug():
    recs = [r for r in db.recommendations("clopidogrel")
            if r["lookup"].get("CYP2C19") == "Poor Metabolizer" and r["population"] == "CVI ACS PCI"]
    assert len(recs) == 1
    assert "Avoid clopidogrel" in recs[0]["text"]
    assert recs[0]["strength"] == "Strong"


def test_every_recommendation_is_traceable_to_a_source():
    rows = db.connect().execute("SELECT DISTINCT guideline_id FROM recommendations").fetchall()
    for (gid,) in rows:
        g = db.guideline(gid)
        assert g["citations"] or g["url"], gid


def test_synthetic_patients_are_valid():
    patients = json.loads(PATIENTS.read_text())
    assert len(patients) == 200
    for p in patients:
        for gene, diplo in p["genotype"].items():
            if not gene.startswith("HLA"):
                assert db.diplotype(gene, diplo), (p["id"], gene, diplo)

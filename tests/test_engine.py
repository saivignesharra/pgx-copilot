import json
from pathlib import Path

import pytest

from engine import db
from engine.match import recommend
from engine.phenotype import resolve
from engine.report import analyse

PATIENTS = json.loads((Path(__file__).resolve().parent.parent
                       / "data/patients/synthetic_patients.json").read_text())


def example_diplotype(gene, lookup_key=None):
    sql = "SELECT diplotype FROM diplotypes WHERE gene = ?"
    args = [gene]
    if lookup_key:
        sql += " AND lookup_key = ?"
        args.append(lookup_key)
    row = db.connect().execute(sql + " LIMIT 1", args).fetchone()
    return row[0] if row else None


def genotype_for(lookup):
    """Build a genotype that should hit exactly this CPIC lookup, or None if impossible."""
    genotype = {}
    for gene, wanted in lookup.items():
        if wanted == "No Result":
            continue
        if gene.startswith("HLA-"):
            allele, status = ("*57:01", "negative") if wanted == "Any Result" else wanted.split()
            genotype[f"{gene} {allele}"] = status
            continue
        diplo = example_diplotype(gene, None if wanted == "Any Result" else wanted)
        if not diplo:
            return None
        genotype[gene] = diplo
    return genotype


def all_cpic_cases():
    rows = db.connect().execute("SELECT drug, population, lookup, text FROM recommendations")
    return [(r[0], r[1], json.loads(r[2]), r[3]) for r in rows]


def test_engine_reproduces_every_cpic_recommendation():
    checked, skipped, failures = 0, 0, []
    for drug, population, lookup, text in all_cpic_cases():
        genotype = genotype_for(lookup)
        if genotype is None:  # e.g. 'xN combinations' — not a real genotype
            skipped += 1
            continue
        recs, _ = recommend(drug, resolve(genotype), {"indication": population}, age=40)
        if text not in {r["text"] for r in recs}:
            failures.append((drug, population, lookup))
        checked += 1

    print(f"\nchecked {checked}, skipped {skipped}")
    assert not failures, failures[:5]
    assert checked > 1900


@pytest.mark.parametrize("genotype, drug, indication, action, phrase", [
    ({"CYP2C19": "*2/*2"}, "clopidogrel", "CVI ACS PCI", "CHANGE_DRUG", "prasugrel or ticagrelor"),
    ({"CYP2C19": "*1/*1"}, "clopidogrel", "CVI ACS PCI", "STANDARD", "standard dose"),
    ({"CYP2D6": "*1/*1x2"}, "codeine", None, "CHANGE_DRUG", "serious toxicity"),
    ({"CYP2D6": "*4/*4"}, "codeine", None, "CHANGE_DRUG", "diminished analgesia"),
    ({"SLCO1B1": "*5/*5"}, "simvastatin", None, "CHANGE_DRUG", "alternative statin"),
    ({"TPMT": "*3A/*3A", "NUDT15": "*1/*1"}, "azathioprine", None, "CHANGE_DRUG", "nonthiopurine"),
    ({"DPYD": "c.1905+1G>A (*2A)/c.1905+1G>A (*2A)"}, "capecitabine", None, "CHANGE_DRUG", "Avoid"),
    ({"HLA-B *57:01": "positive"}, "abacavir", None, "CHANGE_DRUG", "not recommended"),
    ({"HLA-B *57:01": "negative"}, "abacavir", None, "STANDARD", "standard dosing"),
    ({"CYP2C9": "*3/*3"}, "celecoxib", None, "ADJUST_DOSE", "25-50%"),
    ({"CYP2C19": "*2/*2", "CYP2B6": "*1/*1"}, "sertraline", None, "ADJUST_DOSE", "50% reduction"),
])
def test_known_clinical_cases(genotype, drug, indication, action, phrase):
    recs, status = recommend(drug, resolve(genotype), {"indication": indication}, age=50)
    assert status == "ok"
    assert len(recs) == 1
    assert recs[0]["action"] == action
    assert phrase.lower() in recs[0]["text"].lower()


def test_drug_without_guideline():
    assert recommend("paracetamol", {}) == ([], "no_guideline")


def test_missing_gene_is_flagged():
    assert recommend("codeine", resolve({"CYP2C19": "*1/*1"}))[1] == "missing_test"


def test_unknown_diplotype_is_flagged_not_guessed():
    report = analyse({"genotype": {"CYP2C19": "*99/*1"}, "medications": [{"name": "clopidogrel"}]})
    types = {a["type"] for a in report["alerts"]}
    assert "unknown_diplotype" in types
    assert not report["findings"]


def test_clopidogrel_without_indication_asks_for_context():
    recs, status = recommend("clopidogrel", resolve({"CYP2C19": "*2/*2"}))
    assert status == "needs_context"
    assert len({r["population"] for r in recs}) == 3


def test_partial_test_is_flagged():
    report = analyse({"genotype": {"TPMT": "*1/*1"}, "medications": [{"name": "azathioprine"}]})
    assert {"type": "partial_test", "drug": "azathioprine", "missing": ["NUDT15"]} in report["alerts"]


def test_findings_sorted_by_urgency():
    report = analyse({"genotype": {"CYP2C19": "*1/*1", "CYP2D6": "*4/*4"},
                      "medications": [{"name": "omeprazole"}, {"name": "codeine"}]})
    assert report["findings"][0]["drug"] == "codeine"


def test_every_finding_has_a_source():
    for p in PATIENTS:
        for f in analyse(p)["findings"]:
            assert f["source"]["citations"] or f["source"]["url"]


def test_all_synthetic_patients_resolve_cleanly():
    for p in PATIENTS:
        bad = [a for a in analyse(p)["alerts"]
               if a["type"] in ("no_match", "needs_context", "unknown_diplotype")]
        assert not bad, (p["id"], bad)

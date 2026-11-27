import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from agent.pdf import build_pdf
from agent.report import write_report
from engine import inputs
from engine.phenotype import resolve
from engine.report import analyse

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "data/examples"
PATIENTS = json.loads((ROOT / "data/patients/synthetic_patients.json").read_text())


# ---------- inputs ----------

@pytest.mark.parametrize("p", PATIENTS[:20], ids=lambda p: p["id"])
def test_fhir_round_trip(p):
    q = inputs.load("x.json", (ROOT / f"data/fhir/{p['id']}.json").read_bytes())
    assert q["genotype"] == p["genotype"]
    assert q["medications"] == p["medications"]
    assert q["age"] in (p["age"], p["age"] - 1)


def test_pharmcat_report_tsv_matches_pharmcat_phenotypes():
    """Our phenotype calls must agree with PharmCAT's own for every gene in its example report."""
    text = (EXAMPLES / "pharmcat.example.report.tsv").read_text()
    ours = resolve(inputs.from_pharmcat_tsv(text)["genotype"])
    checked = 0
    for row in [r.split("\t") for r in text.splitlines()[2:]]:
        gene, pharmcat_phenotype = row[0], row[2].strip()
        if gene in ours and ours[gene]["kind"] == "diplotype":
            assert ours[gene]["phenotype"] == pharmcat_phenotype, gene
            checked += 1
    assert checked >= 15


def test_pharmcat_outside_call_with_hla_and_mt_rnr1():
    g = inputs.load("calls.tsv", (EXAMPLES / "pharmcat.example.outsideCall.tsv").read_bytes())["genotype"]
    assert g["CYP2D6"] == "*1/*3"
    assert g["HLA-B *57:01"] == "positive" and g["HLA-B *58:01"] == "negative"
    assert g["MT-RNR1"] == "m.1555A>G"
    assert resolve(g)["MT-RNR1"]["known"]


def test_pharmcat_phenotype_json_agrees_with_tsv():
    tsv = inputs.load("r.tsv", (EXAMPLES / "pharmcat.example.report.tsv").read_bytes())["genotype"]
    js = inputs.load("p.json", (EXAMPLES / "pharmcat.example.phenotype.json").read_bytes())["genotype"]
    assert tsv.items() <= js.items()


def test_fhir_skips_stopped_medications():
    bundle = {"resourceType": "Bundle", "entry": [
        {"resource": {"resourceType": "MedicationStatement", "status": "stopped",
                      "medicationCodeableConcept": {"text": "codeine"}}},
        {"resource": {"resourceType": "MedicationRequest", "status": "active",
                      "medicationCodeableConcept": {"coding": [{"display": "Clopidogrel"}]}}},
    ]}
    assert [m["name"] for m in inputs.from_fhir(bundle)["medications"]] == ["clopidogrel"]


def test_bad_file_raises_clear_error():
    with pytest.raises(ValueError, match="Unrecognised"):
        inputs.load("x.json", b'{"hello": 1}')


# ---------- PDF ----------

def test_pdf_builds():
    pdf = build_pdf(write_report(PATIENTS[22]))
    assert pdf.startswith(b"%PDF") and len(pdf) > 3000


# ---------- UI ----------

def test_app_renders_sample_and_manual(monkeypatch):
    monkeypatch.setenv("PGX_LLM_URL", "http://127.0.0.1:9/v1")
    at = AppTest.from_file(str(ROOT / "ui/app.py"), default_timeout=60).run()
    assert not at.exception
    assert at.title[0].value == "Patient SYN-0023"
    expected = sum(f["action"] in ("CHANGE_DRUG", "ADJUST_DOSE", "USE_DOSING_ALGORITHM")
                   for f in analyse(next(p for p in PATIENTS if p["id"] == "SYN-0023"))["findings"])
    assert at.metric[0].value == str(expected)

    at.sidebar.radio[0].set_value("Enter manually").run()
    assert not at.exception
    assert at.title[0].value == "Patient MANUAL"

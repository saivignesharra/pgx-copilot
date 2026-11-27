"""Web app API: the endpoints the front end uses."""
from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_website_at_root_and_app_at_app():
    site = client.get("/")
    assert site.status_code == 200 and "Know which medicines" in site.text
    assert client.get("/assets/favicon.svg").status_code == 200
    app_page = client.get("/app")
    assert app_page.status_code == 200 and "/static/app.js" in app_page.text
    assert client.get("/static/app.js").status_code == 200


def test_patients_and_review():
    ids = [p["id"] for p in client.get("/patients").json()]
    assert len(ids) == 200
    patient = client.get("/patients/SYN-0108").json()
    review = client.post("/review", json=patient).json()
    cyp = next(g for g in review["genes"] if g["gene"] == "CYP2C19")
    assert cyp["effect"] == "change"
    assert cyp["scale"] == "metabolizer" and cyp["position"] == 0
    assert review["genes"][0]["effect"] == "change"  # most severe first


def test_unknown_patient_404():
    assert client.get("/patients/NOPE").status_code == 404


def test_whatif_changes_the_answer():
    r = client.post("/whatif", json={"drug": "clopidogrel", "genotype": {"CYP2C19": "*1/*1"},
                                     "indication": "CVI ACS PCI"}).json()
    assert r["recommendations"][0]["action"] == "STANDARD"


def test_gene_options_start_with_reference():
    opts = client.get("/genes/CYP2C19/options").json()
    assert opts[0]["diplotype"] == "*1/*1"


def test_upload_parses_text_and_rejects_junk():
    ok = client.post("/upload", json={"filename": "calls.tsv", "content": "CYP2D6\t*1/*3"})
    assert ok.json()["genotype"] == {"CYP2D6": "*1/*3"}
    bad = client.post("/upload", json={"filename": "x.json", "content": '{"hello": 1}'})
    assert bad.status_code == 422


def test_pdf_download():
    patient = client.get("/patients/SYN-0108").json()
    r = client.post("/report.pdf", json=patient)
    assert r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")

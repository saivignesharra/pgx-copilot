"""HTTP API, web app and website.  Run:  uvicorn backend.main:app  →  localhost:8000 (site), /app (app)"""
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent import chat, tools
from agent.llm import LLM
from agent.pdf import build_pdf
from agent.report import write_report
from backend.genes import diplotype_options, gene_cards
from engine import db, inputs

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
PATIENTS = {p["id"]: p for p in json.loads((ROOT / "data/patients/synthetic_patients.json").read_text())}

app = FastAPI(title="PGx Copilot", description="CPIC-based pharmacogenomic decision support. "
                                               "For clinician review only.")
llm = LLM()


class Medication(BaseModel):
    name: str
    indication: str | None = None


class Patient(BaseModel):
    id: str | None = None
    age: int | None = None
    sex: str | None = None
    genotype: dict[str, str] = Field(examples=[{"CYP2C19": "*2/*2", "HLA-B *57:01": "negative"}])
    medications: list[Medication]


class Question(BaseModel):
    patient: Patient
    question: str
    history: list[dict] = []


class WhatIf(BaseModel):
    drug: str
    genotype: dict[str, str]
    indication: str | None = None
    age: int | None = None


class Upload(BaseModel):
    filename: str
    content: str


# ---------- engine + agent ----------

@app.get("/health")
def health():
    return {"status": "ok", "llm": llm.model, "llm_available": llm.available(),
            "data_version": db.meta()["source_date"]}


@app.post("/analyse")
def analyse(patient: Patient):
    """Engine only. Deterministic, no LLM."""
    return tools.analyse_patient(patient.model_dump())


@app.post("/review")
def review(patient: Patient):
    """Engine output plus per-gene cards for the web app."""
    p = patient.model_dump()
    analysis = tools.analyse_patient(p)
    return {**analysis, "genes": gene_cards(analysis, p["genotype"])}


@app.post("/whatif")
def whatif(q: WhatIf):
    return tools.get_recommendation(q.drug, q.genotype, q.indication, q.age)


@app.post("/report")
def report(patient: Patient, use_llm: bool = True):
    """Clinician report. Uses the LLM if reachable and verified; otherwise the template."""
    return write_report(patient.model_dump(), llm if use_llm and llm.available() else None)


@app.post("/report.pdf")
def report_pdf(patient: Patient):
    pdf = build_pdf(write_report(patient.model_dump()))
    name = f'pgx_{patient.id or "report"}.pdf'
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/chat")
def ask(q: Question):
    if not llm.available():
        raise HTTPException(503, f"LLM not reachable at {llm.url}. Start Ollama or set PGX_LLM_URL.")
    return chat.ask(q.question, q.patient.model_dump(), llm, q.history)


# ---------- data for the web app ----------

@app.get("/patients")
def patients():
    return [{"id": p["id"], "age": p["age"], "sex": p["sex"]} for p in PATIENTS.values()]


@app.get("/patients/{pid}")
def patient(pid: str):
    if pid not in PATIENTS:
        raise HTTPException(404, f"No patient {pid}")
    return PATIENTS[pid]


@app.get("/genes/{gene}/options")
def gene_options(gene: str):
    return diplotype_options(gene)


@app.get("/drugs")
def drugs():
    return db.pgx_drugs()


@app.post("/upload")
def upload(f: Upload):
    """Parse a FHIR bundle, PharmCAT output or patient JSON sent as text."""
    try:
        return inputs.load(f.filename, f.content)
    except (ValueError, KeyError, json.JSONDecodeError) as e:
        raise HTTPException(422, f"Couldn't read {f.filename}: {e}")


# ---------- website at /, web app at /app ----------

SITE = ROOT / "site"

if WEB.exists():
    app.mount("/static", StaticFiles(directory=WEB), name="static")

    @app.get("/app", include_in_schema=False)
    def web_app():
        return FileResponse(WEB / "index.html")

if SITE.exists():
    app.mount("/assets", StaticFiles(directory=SITE / "assets"), name="site-assets")

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(SITE / "index.html")
elif WEB.exists():
    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(WEB / "index.html")

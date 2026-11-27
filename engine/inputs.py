"""Turn uploaded files into the patient dict the engine expects.

Supported:
  - Patient JSON          {"genotype": {...}, "medications": [...]}
  - FHIR R4/R5 Bundle     Patient + genotype Observations + MedicationStatement/Request
  - PharmCAT report.tsv   (run PharmCAT on a VCF first)
  - PharmCAT outside-call TSV   gene<TAB>diplotype
  - PharmCAT phenotype.json
"""
import json
import re
from datetime import date

from engine import db

HLA_ALLELES = {"HLA-A": ["*31:01"], "HLA-B": ["*15:02", "*57:01", "*58:01"]}
GENE_STUDIED = "48018-6"


def add_call(genotype, gene, value):
    """Add one gene result. Skips genes we have no table for and uncallable results."""
    gene, value = gene.strip(), (value or "").strip()
    if not value or "unknown" in value.lower() or value.lower() in ("n/a", "no call"):
        return
    if gene in HLA_ALLELES:
        status = re.match(r"(\*\d+:\d+)\s+(positive|negative)$", value, re.I)
        if status:
            genotype[f"{gene} {status[1]}"] = status[2].lower()
        else:  # a diplotype like *15:02/*57:01
            present = value.replace(gene, "").split("/")
            for allele in HLA_ALLELES[gene]:
                genotype[f"{gene} {allele}"] = "positive" if allele in present else "negative"
    elif gene in db.table_genes() or gene in db.lookup_genes():
        if gene == "MT-RNR1" and not value.startswith(("m.", "Reference")):
            value = f"m.{value}"  # PharmCAT writes 1555A>G, CPIC tables use m.1555A>G
        genotype[gene] = value


# ---------- PharmCAT ----------

def from_pharmcat_tsv(text):
    rows = [r.split("\t") for r in text.strip().splitlines() if r.strip()]
    if rows and rows[0][0].startswith("PharmCAT"):  # report.tsv: version line, header, data
        header = rows[1]
        gene_i, diplo_i = header.index("Gene"), header.index("Source Diplotype")
        rows = [(r[gene_i], r[diplo_i]) for r in rows[2:] if len(r) > diplo_i]
    genotype = {}
    for gene, diplo, *_ in rows:
        add_call(genotype, gene, diplo)
    return {"genotype": genotype, "medications": []}


def from_pharmcat_phenotype(data):
    genotype = {}
    for gene, report in data["geneReports"].items():
        calls = report.get("sourceDiplotypes") or []
        if not calls:
            continue
        a1, a2 = calls[0].get("allele1"), calls[0].get("allele2")
        names = [a["name"] for a in (a1, a2) if a]
        add_call(genotype, gene, "/".join(names))
    return {"genotype": genotype, "medications": []}


# ---------- FHIR ----------

def _text(concept):
    if not concept:
        return None
    if concept.get("text"):
        return concept["text"]
    codings = concept.get("coding") or []
    return codings[0].get("display") if codings else None


def _age(birth_date):
    if not birth_date:
        return None
    y, m, d = (int(x) for x in (birth_date + "-01-01")[:10].split("-"))
    today = date.today()
    return today.year - y - ((today.month, today.day) < (m, d))


def from_fhir(bundle):
    patient = {"genotype": {}, "medications": []}
    for entry in bundle.get("entry", []):
        res = entry.get("resource", {})
        kind = res.get("resourceType")

        if kind == "Patient":
            patient["id"] = res.get("id")
            patient["age"] = _age(res.get("birthDate"))
            patient["sex"] = {"male": "M", "female": "F"}.get(res.get("gender"))

        elif kind == "Observation":
            gene = None
            for comp in res.get("component", []):
                codes = [c.get("code") for c in comp.get("code", {}).get("coding", [])]
                if GENE_STUDIED in codes:
                    gene = _text(comp.get("valueCodeableConcept"))
            value = _text(res.get("valueCodeableConcept")) or res.get("valueString")
            if gene and value:
                add_call(patient["genotype"], gene, value)

        elif kind in ("MedicationStatement", "MedicationRequest"):
            if res.get("status") in ("stopped", "cancelled", "entered-in-error", "completed"):
                continue
            med = res.get("medicationCodeableConcept") or (res.get("medication") or {}).get("concept")
            name = _text(med)
            reasons = res.get("reasonCode") or [r.get("concept") for r in res.get("reason", [])]
            if name:
                patient["medications"].append(
                    {"name": name.lower(), "indication": _text(reasons[0]) if reasons else None})
    return patient


# ---------- entry point ----------

def load(filename, raw):
    """Detect format from name/content and return a patient dict."""
    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    if filename.lower().endswith((".tsv", ".txt")):
        return from_pharmcat_tsv(text)

    data = json.loads(text)
    if data.get("resourceType") == "Bundle":
        return from_fhir(data)
    if "geneReports" in data:
        return from_pharmcat_phenotype(data)
    if "genotype" in data:
        data.setdefault("medications", [])
        return data
    raise ValueError("Unrecognised file. Expected patient JSON, FHIR Bundle, or PharmCAT output.")

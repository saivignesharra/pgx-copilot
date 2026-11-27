"""Full pipeline: patient in, structured findings out. No LLM anywhere in here."""
from engine import db
from engine.match import ACTIONS, recommend
from engine.phenotype import describe, resolve


def _source(guideline_id):
    g = db.guideline(guideline_id)
    return {"name": g["name"].replace("Annotation of ", ""), "url": g["url"],
            "version": g["version"], "citations": g["citations"]}


def analyse(patient):
    phenotypes = resolve(patient.get("genotype", {}))
    findings, alerts, no_guideline = [], [], []

    for med in patient.get("medications", []):
        drug = med["name"].lower()
        recs, status = recommend(drug, phenotypes, med, patient.get("age"))

        if status == "no_guideline":
            no_guideline.append(drug)
            continue
        if status in ("missing_test", "no_match"):
            genes = db.genes_for_drug(drug)
            alerts.append({"type": status, "drug": drug, "genes": genes,
                           "missing": [g for g in genes if g not in phenotypes]})
            continue
        if status == "needs_context":
            alerts.append({"type": "needs_context", "drug": drug,
                           "options": sorted({r["population"] for r in recs})})

        untested = sorted({g for r in recs for g, v in r["lookup"].items()
                           if v == "No Result" and g in db.genes_for_drug(drug)})
        if untested:
            alerts.append({"type": "partial_test", "drug": drug, "missing": untested})

        for r in recs:
            findings.append({
                "drug": drug,
                "action": r["action"],
                "recommendation": r["text"],
                "strength": r["strength"],
                "population": r["population"] or "general",
                "implications": [i for i in r["implications"] if not i.strip().endswith(": n/a")],
                "matched_on": {g: v for g, v in r["lookup"].items()},
                "source": _source(r["guideline_id"]),
            })

    for p in phenotypes.values():
        if p["kind"] == "diplotype" and not p["known"]:
            alerts.append({"type": "unknown_diplotype", "gene": p["gene"], "diplotype": p["diplotype"]})

    findings.sort(key=lambda f: ACTIONS.index(f["action"]))
    m = db.meta()

    return {
        "patient_id": patient.get("id"),
        "phenotypes": {g: describe(p) for g, p in phenotypes.items()},
        "findings": findings,
        "alerts": alerts,
        "no_guideline": no_guideline,
        "data_version": f'{m["source_date"]} ({m["source_commit"][:7]})',
        "disclaimer": "Decision support for clinician review only. Not a prescription.",
    }

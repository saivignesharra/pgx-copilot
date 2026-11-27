"""Export synthetic patients as FHIR R4 Bundles (genomics-reporting style genotype Observations)."""
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "fhir"
LOINC = "http://loinc.org"


def genotype_obs(pid, i, gene, value):
    return {"resource": {
        "resourceType": "Observation",
        "id": f"{pid}-gt-{i}",
        "status": "final",
        "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category",
                                  "code": "laboratory"}]}],
        "code": {"coding": [{"system": LOINC, "code": "84413-4", "display": "Genotype display name"}]},
        "subject": {"reference": f"Patient/{pid}"},
        "valueCodeableConcept": {"text": value},
        "component": [{
            "code": {"coding": [{"system": LOINC, "code": "48018-6", "display": "Gene studied [ID]"}]},
            "valueCodeableConcept": {"coding": [{"system": "http://www.genenames.org/geneId",
                                                 "display": gene}], "text": gene},
        }],
    }}


def bundle(p):
    pid = p["id"]
    entries = [{"resource": {
        "resourceType": "Patient", "id": pid,
        "gender": {"M": "male", "F": "female"}[p["sex"]],
        "birthDate": f"{date.today().year - p['age']}-01-01",
    }}]

    for i, (key, value) in enumerate(p["genotype"].items()):
        if key.startswith("HLA-"):
            gene, allele = key.split()
            entries.append(genotype_obs(pid, i, gene, f"{allele} {value}"))
        else:
            entries.append(genotype_obs(pid, i, key, value))

    for i, m in enumerate(p["medications"]):
        res = {"resourceType": "MedicationStatement", "id": f"{pid}-med-{i}", "status": "active",
               "subject": {"reference": f"Patient/{pid}"},
               "medicationCodeableConcept": {"text": m["name"]}}
        if m["indication"]:
            res["reasonCode"] = [{"text": m["indication"]}]
        entries.append({"resource": res})

    return {"resourceType": "Bundle", "type": "collection", "entry": entries}


def main(n=20):
    OUT.mkdir(exist_ok=True)
    patients = json.loads((ROOT / "data/patients/synthetic_patients.json").read_text())
    for p in patients[:n]:
        (OUT / f"{p['id']}.json").write_text(json.dumps(bundle(p), indent=2))
    print(f"Wrote {n} FHIR bundles to data/fhir/")


if __name__ == "__main__":
    main()

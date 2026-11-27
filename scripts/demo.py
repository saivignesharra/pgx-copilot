"""Print a plain-text report.  Usage: python scripts/demo.py [SYN-0001]"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from engine.report import analyse  # noqa: E402

patients = json.loads((ROOT / "data/patients/synthetic_patients.json").read_text())
pid = sys.argv[1] if len(sys.argv) > 1 else patients[0]["id"]
patient = next(p for p in patients if p["id"] == pid)
report = analyse(patient)

print(f"Patient {pid}  (age {patient['age']}, {patient['sex']})   data: {report['data_version']}\n")
print("Phenotypes")
for line in report["phenotypes"].values():
    print(f"  {line}")

print("\nFindings")
for f in report["findings"]:
    cite = f["source"]["citations"][0] if f["source"]["citations"] else {}
    print(f"  [{f['action']}] {f['drug']}  ({f['strength']})")
    print(f"    {f['recommendation']}")
    print(f"    Source: {f['source']['name']}  PMID {cite.get('pmid', '-')}")

if report["alerts"]:
    print("\nAlerts")
    for a in report["alerts"]:
        print(f"  {a['type']}: {a.get('drug') or a.get('gene')}  {a.get('missing') or a.get('options') or ''}")

print(f"\nNo PGx guideline: {', '.join(report['no_guideline']) or '-'}")
print(f"\n{report['disclaimer']}")

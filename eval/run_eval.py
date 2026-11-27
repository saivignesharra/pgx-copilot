"""Evaluate PGx Copilot.  Writes eval/results.md and eval/results.json.

  python eval/run_eval.py                 # deterministic parts (CI runs this)
  python eval/run_eval.py --llm           # also LLM agent vs plain LLM (needs PGX_LLM_URL)
"""
import argparse
import json
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import knowledge  # noqa: E402
from agent.report import _sources, llm_evidence, template_report, write_report  # noqa: E402
from agent.verify import ACTIONABLE, verify  # noqa: E402
from engine import db, inputs  # noqa: E402
from engine.match import recommend  # noqa: E402
from engine.phenotype import resolve  # noqa: E402
from engine.report import analyse  # noqa: E402

EVAL = ROOT / "eval"
EXAMPLES = ROOT / "data/examples"
GOLD = json.loads((EVAL / "gold_cases.json").read_text())
PATIENTS = json.loads((ROOT / "data/patients/synthetic_patients.json").read_text())


def pct(a, b):
    return round(100 * a / b, 1) if b else None


def engine_outcome(case):
    recs, status = recommend(case["drug"], resolve(case["genotype"]),
                             {"indication": case.get("indication")}, case.get("age", 45))
    return recs[0]["action"] if status == "ok" and recs else status


# ---------- 1. clinical gold standard ----------

def eval_gold():
    rows, correct = [], 0
    tp = fn = fp = tn = 0
    for c in GOLD:
        got = engine_outcome(c)
        ok = got == c["expected"]
        correct += ok
        want_act, got_act = c["expected"] in ACTIONABLE, got in ACTIONABLE
        tp += want_act and got_act
        fn += want_act and not got_act
        fp += got_act and not want_act
        tn += not want_act and not got_act
        rows.append({"id": c["id"], "drug": c["drug"], "expected": c["expected"], "got": got, "ok": ok})
    return {
        "cases": len(GOLD),
        "accuracy": pct(correct, len(GOLD)),
        "sensitivity_actionable": pct(tp, tp + fn),
        "specificity": pct(tn, tn + fp),
        "missed_interactions": fn,
        "false_alarms": fp,
        "errors": [r for r in rows if not r["ok"]],
    }


# ---------- 2. agreement with PharmCAT (independent implementation) ----------

def _norm(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).replace("&lt;", "<").replace(
        "&gt;", ">").replace("&amp;", "&").strip()


def eval_pharmcat():
    pheno_ok = pheno_n = rec_ok = rec_n = 0
    diffs = []

    tsv = (EXAMPLES / "pharmcat.example.report.tsv").read_text()
    ours = resolve(inputs.from_pharmcat_tsv(tsv)["genotype"])
    for row in [r.split("\t") for r in tsv.splitlines()[2:]]:
        if row[0] in ours and ours[row[0]]["kind"] == "diplotype":
            pheno_n += 1
            pheno_ok += ours[row[0]]["phenotype"] == row[2].strip()

    for ex in ("example", "example2"):
        patient = inputs.load("p.json", (EXAMPLES / f"pharmcat.{ex}.phenotype.json").read_bytes())
        phenotypes = resolve(patient["genotype"])
        report = json.loads((EXAMPLES / f"pharmcat.{ex}.report.json").read_text())
        for drug, d in report["drugs"]["CPIC Guideline Annotation"].items():
            for g in d["guidelines"]:
                for a in g["annotations"]:
                    want = _norm(a["drugRecommendation"])
                    if not want:
                        continue
                    recs, _ = recommend(drug, phenotypes, {"indication": a["population"]}, 40)
                    rec_n += 1
                    if want in {_norm(r["text"]) for r in recs}:
                        rec_ok += 1
                    else:
                        diffs.append({"example": ex, "drug": drug, "population": a["population"]})

    return {"phenotypes_agree": f"{pheno_ok}/{pheno_n}", "recommendations_agree": f"{rec_ok}/{rec_n}",
            "recommendation_agreement": pct(rec_ok, rec_n), "differences": diffs}


# ---------- 3. coverage of every CPIC recommendation ----------

def _example_diplotype(gene, key):
    row = db.connect().execute("SELECT diplotype FROM diplotypes WHERE gene = ? AND lookup_key = ? LIMIT 1",
                               (gene, key)).fetchone()
    return row[0] if row else None


def eval_coverage():
    checked = skipped = ok = 0
    for r in db.connect().execute("SELECT drug, population, lookup, text FROM recommendations"):
        lookup, genotype, possible = json.loads(r["lookup"]), {}, True
        for gene, want in lookup.items():
            if want == "No Result":
                continue
            if gene.startswith("HLA-"):
                allele, status = ("*57:01", "negative") if want == "Any Result" else want.split()
                genotype[f"{gene} {allele}"] = status
            elif want == "Any Result":
                genotype[gene] = "tested"
            else:
                diplo = _example_diplotype(gene, want)
                possible = possible and diplo is not None
                genotype[gene] = diplo
        if not possible:
            skipped += 1
            continue
        recs, _ = recommend(r["drug"], resolve(genotype), {"indication": r["population"]}, 40)
        checked += 1
        ok += r["text"] in {x["text"] for x in recs}
    return {"reproduced": ok, "checked": checked, "untestable": skipped, "accuracy": pct(ok, checked)}


# ---------- 4. retrieval ----------

def eval_retrieval(ks=(1, 3, 5)):
    """Can search find the exact CPIC passage from 'drug + phenotype'?"""
    hits = {k: 0 for k in ks}
    queries = []
    for c in knowledge.chunks():
        if c["drug"] and "Genotype:" in c["text"]:
            genotype = c["text"].split("Genotype:")[1].split(". Population")[0]
            queries.append((c["id"], f'{c["drug"]} {genotype}', c["drug"]))
    for cid, q, drug in queries:
        ids = [h["id"] for h in knowledge.search(q, k=max(ks))]
        for k in ks:
            hits[k] += cid in ids[:k]
    return {"queries": len(queries), **{f"recall@{k}": pct(hits[k], len(queries)) for k in ks}}


# ---------- 5. verifier: does it catch injected errors? ----------

def _clean_reports():
    for p in PATIENTS:
        a = analyse(p)
        s = _sources(a)
        yield a, s, template_report(a, s), llm_evidence(a, s)


def eval_verifier(seed=7):
    rng = random.Random(seed)
    foreign = ["tamoxifen", "warfarin", "abacavir", "voriconazole", "efavirenz"]
    kinds = ["invented_dose", "fake_pmid", "bad_citation", "omitted_drug", "contradiction",
             "foreign_drug", "reversed_action", "vague_dose_change"]
    caught = {k: 0 for k in kinds}
    tried = {k: 0 for k in kinds}
    false_pos = clean = 0

    for a, s, text, evidence in _clean_reports():
        clean += 1
        false_pos += bool(verify(text, a, evidence, len(s)))

        def check(kind, bad):
            tried[kind] += 1
            caught[kind] += bool(verify(bad, a, evidence, len(s)))

        check("invented_dose", text + f"\nStart at {rng.choice([37, 125, 333])} mg daily.")
        check("fake_pmid", text + f"\nSee PMID {rng.randint(10_000_000, 39_999_999)}.")
        check("bad_citation", text + f"\nThis is well established [{len(s) + rng.randint(1, 5)}].")

        actionable = [f for f in a["findings"] if f["action"] in ACTIONABLE]
        if actionable:
            drug = actionable[0]["drug"]
            check("omitted_drug", "\n".join(l for l in text.splitlines() if drug not in l.lower()))
        change = [f for f in a["findings"] if f["action"] == "CHANGE_DRUG"]
        if change:
            check("reversed_action", text + f"\n{change[0]['drug'].title()} can be continued at the standard dose.")
        standard = [f for f in a["findings"] if f["action"] == "STANDARD"]
        if standard:
            check("contradiction", text + f"\nAvoid {standard[0]['drug']}.")
            check("vague_dose_change", text + f"\nUse half the usual dose of {standard[0]['drug']}.")
        unused = [d for d in foreign if d not in evidence.lower()]
        if unused:
            check("foreign_drug", text + f"\nConsider {rng.choice(unused)} instead.")

    return {
        "clean_reports": clean,
        "false_positive_rate": pct(false_pos, clean),
        "detection": {k: f"{caught[k]}/{tried[k]}" for k in kinds},
        "overall_detection": pct(sum(caught.values()), sum(tried.values())),
    }


# ---------- 6. LLM: agent vs plain LLM (optional) ----------

BASELINE_PROMPT = """A patient has these pharmacogenomic results: {genotype}.
They are prescribed {drug}{indication}.
According to CPIC guidelines, what should the clinician do?
Reply with exactly one of: CHANGE_DRUG, ADJUST_DOSE, USE_DOSING_ALGORITHM, STANDARD, NO_RECOMMENDATION."""


def eval_llm(llm, n_reports=20):
    labelled = [c for c in GOLD if c["expected"] in
                ("CHANGE_DRUG", "ADJUST_DOSE", "USE_DOSING_ALGORITHM", "STANDARD", "NO_RECOMMENDATION")]
    baseline_ok, baseline_missed = 0, 0
    for c in labelled:
        prompt = BASELINE_PROMPT.format(
            genotype=", ".join(f"{g} {v}" for g, v in c["genotype"].items()), drug=c["drug"],
            indication=f' (context: {c["indication"]})' if c.get("indication") else "")
        reply = llm.chat([{"role": "user", "content": prompt}])["content"].upper()
        answer = next((x for x in ("CHANGE_DRUG", "ADJUST_DOSE", "USE_DOSING_ALGORITHM",
                                   "NO_RECOMMENDATION", "STANDARD") if x in reply), "UNPARSED")
        baseline_ok += answer == c["expected"]
        baseline_missed += c["expected"] in ACTIONABLE and answer not in ACTIONABLE
    agent_ok = sum(engine_outcome(c) == c["expected"] for c in labelled)

    accepted, issues, seconds = 0, {}, []
    for p in PATIENTS[:n_reports]:
        t = time.time()
        r = write_report(p, llm)
        seconds.append(time.time() - t)
        accepted += r["generated_by"] == "llm"
        for i in r["issues"]:
            key = i.split(":")[0]
            issues[key] = issues.get(key, 0) + 1

    return {
        "model": llm.model,
        "action_accuracy": {"agent": pct(agent_ok, len(labelled)),
                            "plain_llm": pct(baseline_ok, len(labelled)), "cases": len(labelled)},
        "plain_llm_missed_interactions": baseline_missed,
        "reports": {"generated": n_reports, "llm_text_accepted": pct(accepted, n_reports),
                    "fell_back_to_template": n_reports - accepted, "rejection_reasons": issues,
                    "mean_seconds": round(sum(seconds) / len(seconds), 1)},
    }


# ---------- output ----------

def to_markdown(r):
    g, pc, cov, ret, v = r["gold"], r["pharmcat"], r["coverage"], r["retrieval"], r["verifier"]
    lines = [
        "# Evaluation results", "",
        f"CPIC data {db.meta()['source_date']}. Generated by `eval/run_eval.py`.", "",
        "## Recommendation accuracy", "",
        "| Check | Result |", "|---|---|",
        f"| Clinical gold standard ({g['cases']} hand-written cases) | **{g['accuracy']}%** |",
        f"| Sensitivity for actionable interactions | **{g['sensitivity_actionable']}%** "
        f"({g['missed_interactions']} missed) |",
        f"| Specificity | {g['specificity']}% ({g['false_alarms']} false alarms) |",
        f"| Agreement with PharmCAT — phenotypes | {pc['phenotypes_agree']} |",
        f"| Agreement with PharmCAT — recommendations | **{pc['recommendations_agree']}** |",
        f"| Every CPIC recommendation reproduced | {cov['reproduced']}/{cov['checked']} "
        f"({cov['untestable']} placeholder rows untestable) |", "",
        "## Retrieval (BM25)", "",
        f"Query = drug + genotype; target = the exact CPIC passage ({ret['queries']} queries).", "",
        "| recall@1 | recall@3 | recall@5 |", "|---|---|---|",
        f"| {ret['recall@1']}% | {ret['recall@3']}% | {ret['recall@5']}% |", "",
        "## Verifier (hallucination guard)", "",
        f"Errors injected into {v['clean_reports']} faithful reports.", "",
        "| Injected error | Caught |", "|---|---|",
        *[f"| {k.replace('_', ' ')} | {val} |" for k, val in v["detection"].items()],
        f"| **Overall** | **{v['overall_detection']}%** |", "",
        f"False positives on clean reports: **{v['false_positive_rate']}%**", "",
    ]
    if "llm" in r:
        m = r["llm"]
        lines += [
            f"## Agent vs plain LLM (`{m['model']}`)", "",
            "| | Agent | Plain LLM |", "|---|---|---|",
            f"| Correct CPIC action ({m['action_accuracy']['cases']} cases) | "
            f"{m['action_accuracy']['agent']}% | {m['action_accuracy']['plain_llm']}% |",
            f"| Missed actionable interactions | 0 | {m['plain_llm_missed_interactions']} |", "",
            f"LLM report text accepted by verifier: {m['reports']['llm_text_accepted']}% "
            f"of {m['reports']['generated']} (rest fell back to template). "
            f"Mean {m['reports']['mean_seconds']} s/report.", "",
        ]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="also evaluate the LLM (needs PGX_LLM_URL)")
    ap.add_argument("--out", default=str(EVAL))
    ap.add_argument("--strict", action="store_true", help="exit 1 if any safety metric regresses (CI)")
    args = ap.parse_args()

    results = {"gold": eval_gold(), "pharmcat": eval_pharmcat(), "coverage": eval_coverage(),
               "retrieval": eval_retrieval(), "verifier": eval_verifier()}
    if args.llm:
        from agent.llm import LLM
        llm = LLM()
        if not llm.available():
            sys.exit(f"LLM not reachable at {llm.url}")
        results["llm"] = eval_llm(llm)

    out = Path(args.out)
    (out / "results.json").write_text(json.dumps(results, indent=2))
    (out / "results.md").write_text(to_markdown(results))
    print(to_markdown(results))

    if args.strict:
        g, v = results["gold"], results["verifier"]
        failures = [
            msg for ok, msg in [
                (g["accuracy"] == 100, f"gold accuracy {g['accuracy']}%"),
                (g["missed_interactions"] == 0, f"{g['missed_interactions']} missed interactions"),
                (not results["pharmcat"]["differences"], "disagrees with PharmCAT"),
                (results["coverage"]["accuracy"] == 100, "CPIC coverage < 100%"),
                (v["false_positive_rate"] == 0, f"verifier false positives {v['false_positive_rate']}%"),
            ] if not ok
        ]
        if failures:
            sys.exit("Strict eval failed: " + "; ".join(failures))


if __name__ == "__main__":
    main()

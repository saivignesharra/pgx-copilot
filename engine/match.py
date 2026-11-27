"""Step 3–4: find the CPIC recommendation that fits a patient's phenotypes."""
import re

from engine import db

# CHANGE_DRUG only when CPIC's advice *opens* with avoid / switch.
AVOID = re.compile(
    r"^(if [^,]+, )?("
    r"avoid|do not use|"
    r"(select|prescribe|recommend|consider|use|choose) (an? )?(clinically appropriate )?"
    r"(alternative|nonthiopurine|hormonal|antidepressant)|"
    r"[^.]* (is|are) (relatively )?(not recommended|contraindicated))",
    re.I,
)

# Most to least urgent; reports are sorted in this order.
ACTIONS = ["CHANGE_DRUG", "ADJUST_DOSE", "USE_DOSING_ALGORITHM",
           "INDETERMINATE", "NO_RECOMMENDATION", "STANDARD"]


def gene_matches(wanted, result):
    if wanted == "Any Result":
        return result is not None
    if wanted == "No Result":
        return result is None
    if result is None:
        return False
    if result["kind"] == "hla":
        allele, status = wanted.split()
        return result["alleles"].get(allele) == status
    return result["lookup_key"] == wanted


def rec_matches(rec, phenotypes):
    return all(gene_matches(v, phenotypes.get(g)) for g, v in rec["lookup"].items())


def pick_population(recs, med, age):
    """CPIC splits some advice by clinical context (e.g. clopidogrel by indication)."""
    by_pop = {}
    for r in recs:
        by_pop.setdefault(r["population"] or "general", []).append(r)
    if len(by_pop) == 1:
        return recs, None

    context = med.get("indication")
    if context in by_pop:
        return by_pop[context], None

    age_pop = "pediatrics" if age is not None and age < 18 else "adults"
    for pop in (age_pop, "child >40kg_adult"):
        if pop in by_pop and age is not None:
            return by_pop[pop], None

    return recs, sorted(by_pop)  # ambiguous: clinician must pick the context


def classify(rec, drug, phenotypes):
    text = rec["text"].lower()
    if drug == "warfarin":
        return "USE_DOSING_ALGORITHM"
    if text.startswith("no recommendation"):
        return "NO_RECOMMENDATION"
    matched = [phenotypes[g] for g in rec["lookup"] if g in phenotypes]
    if any(p.get("lookup_key") in ("n/a", "Indeterminate") for p in matched):
        return "INDETERMINATE"
    if rec["alternate_drug"] and AVOID.match(text):
        return "CHANGE_DRUG"
    if rec["dosing_info"] or rec["alternate_drug"]:
        return "ADJUST_DOSE"
    return "STANDARD"


def recommend(drug, phenotypes, med=None, age=None):
    """
    Returns (recs, status) where status is one of:
      ok | no_guideline | missing_test | no_match | needs_context
    """
    drug = drug.lower()
    med = med or {}
    genes = db.genes_for_drug(drug)
    if not genes:
        return [], "no_guideline"

    hits = [r for r in db.recommendations(drug) if rec_matches(r, phenotypes)]
    if not hits:
        missing = [g for g in genes if g not in phenotypes]
        return [], "missing_test" if missing else "no_match"

    hits, options = pick_population(hits, med, age)

    seen, unique = set(), []
    for r in hits:
        key = (r["population"], r["text"])
        if key not in seen:
            seen.add(key)
            r["action"] = classify(r, drug, phenotypes)
            unique.append(r)

    return unique, "needs_context" if options else "ok"

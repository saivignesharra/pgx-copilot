"""Per-gene view model for the web app: where a phenotype sits on its scale, and its clinical effect."""
from agent.verify import ACTIONABLE
from engine import db
from engine.phenotype import resolve

METABOLIZER = ["Poor", "Intermediate", "Normal", "Rapid", "Ultrarapid"]
FUNCTION = ["Poor", "Decreased", "Normal", "Increased"]

# Phenotype → (scale, position)
_SCALES = {
    "Poor Metabolizer": ("metabolizer", 0), "Likely Poor Metabolizer": ("metabolizer", 0),
    "Intermediate Metabolizer": ("metabolizer", 1), "Likely Intermediate Metabolizer": ("metabolizer", 1),
    "Possible Intermediate Metabolizer": ("metabolizer", 1),
    "Normal Metabolizer": ("metabolizer", 2), "Rapid Metabolizer": ("metabolizer", 3),
    "Ultrarapid Metabolizer": ("metabolizer", 4),
    "Poor Function": ("function", 0), "Decreased Function": ("function", 1),
    "Possible Decreased Function": ("function", 1), "Normal Function": ("function", 2),
    "Increased Function": ("function", 3),
}

SEVERITY = {"CHANGE_DRUG": 3, "ADJUST_DOSE": 2, "USE_DOSING_ALGORITHM": 2}


def gene_cards(analysis, genotype):
    phenotypes = resolve(genotype)
    cards = []
    for gene, p in phenotypes.items():
        drugs = [f for f in analysis["findings"] if gene in f["matched_on"]
                 and f["matched_on"][gene] not in ("No Result", "Any Result")]
        level = max((SEVERITY.get(f["action"], 1) for f in drugs), default=0)
        card = {
            "gene": gene,
            "kind": p["kind"],
            "effect": ["none", "fine", "adjust", "change"][level],
            "drugs": [{"drug": f["drug"], "action": f["action"]} for f in drugs],
        }
        if p["kind"] == "hla":
            card.update(result=", ".join(f"{a} {s}" for a, s in p["alleles"].items()),
                        phenotype="Positive" if "positive" in p["alleles"].values() else "Negative")
        else:
            scale, pos = _SCALES.get(p["phenotype"], (None, None))
            allele_fn = db.alleles(gene)
            card.update(
                diplotype=p["diplotype"], phenotype=p["phenotype"], activity_score=p["activity_score"],
                scale=scale, position=pos,
                steps=METABOLIZER if scale == "metabolizer" else FUNCTION if scale == "function" else None,
                alleles=[{"name": a, "function": allele_fn.get(a)} for a in p["diplotype"].split("/")],
            )
        cards.append(card)

    order = {"change": 0, "adjust": 1, "fine": 2, "none": 3}
    return sorted(cards, key=lambda c: order[c["effect"]])


def diplotype_options(gene, limit=60):
    """Common-looking diplotypes for the what-if picker (short names first)."""
    rows = db.connect().execute(
        "SELECT diplotype, phenotype, activity_score FROM diplotypes WHERE gene = ? "
        "ORDER BY length(diplotype), diplotype LIMIT ?", (gene, limit))
    return [dict(r) for r in rows]


def is_actionable(action):
    return action in ACTIONABLE

"""Tools the agent (and MCP clients) can call. Thin wrappers over the engine — no LLM here."""
from agent import knowledge
from engine import db
from engine.match import recommend
from engine.phenotype import describe, resolve
from engine.report import analyse


def analyse_patient(patient: dict) -> dict:
    """Full pharmacogenomic review of a patient (genotype + medications)."""
    return analyse(patient)


def get_phenotype(gene: str, diplotype: str) -> dict:
    """Phenotype for one gene result, e.g. CYP2C19 *1/*2 → Intermediate Metabolizer."""
    result = resolve({gene: diplotype})[gene]
    return {"gene": gene, "diplotype": diplotype, "phenotype": result["phenotype"],
            "activity_score": result["activity_score"], "known": result["known"],
            "label": describe(result)}


def get_recommendation(drug: str, genotype: dict, indication: str = None, age: int = None) -> dict:
    """CPIC recommendation for one drug given a genotype. Use for 'what if' questions."""
    recs, status = recommend(drug, resolve(genotype), {"indication": indication}, age)
    return {
        "drug": drug.lower(),
        "status": status,
        "genes_needed": db.genes_for_drug(drug),
        "recommendations": [
            {"action": r["action"], "text": r["text"], "strength": r["strength"],
             "population": r["population"] or "general",
             "source": db.guideline(r["guideline_id"])["name"].replace("Annotation of ", "")}
            for r in recs
        ],
    }


def search_guidelines(query: str, drug: str = None, k: int = 5) -> list:
    """Search CPIC guideline text. Returns passages with their source."""
    return [{"text": h["text"], "source": h["source"]} for h in knowledge.search(query, drug, k)]


def check_missing_tests(medications: list, genotype: dict) -> list:
    """Drugs on the list that have a CPIC gene guideline but no matching test result."""
    tested = set(resolve(genotype))
    out = []
    for name in medications:
        genes = db.genes_for_drug(name)
        missing = [g for g in genes if g not in tested]
        if missing:
            out.append({"drug": name.lower(), "missing": missing})
    return out


# OpenAI-style tool specs for the chat agent (the MCP server reads the functions directly).
SPECS = [
    {"type": "function", "function": {
        "name": "search_guidelines",
        "description": search_guidelines.__doc__,
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"},
            "drug": {"type": "string", "description": "Optional drug name to filter by"},
        }, "required": ["query"]},
    }},
    {"type": "function", "function": {
        "name": "get_recommendation",
        "description": get_recommendation.__doc__,
        "parameters": {"type": "object", "properties": {
            "drug": {"type": "string"},
            "genotype": {"type": "object", "description": 'e.g. {"CYP2C19": "*1/*2"}'},
            "indication": {"type": "string"},
            "age": {"type": "integer"},
        }, "required": ["drug", "genotype"]},
    }},
    {"type": "function", "function": {
        "name": "get_phenotype",
        "description": get_phenotype.__doc__,
        "parameters": {"type": "object", "properties": {
            "gene": {"type": "string"}, "diplotype": {"type": "string"},
        }, "required": ["gene", "diplotype"]},
    }},
]

REGISTRY = {"search_guidelines": search_guidelines, "get_recommendation": get_recommendation,
            "get_phenotype": get_phenotype}

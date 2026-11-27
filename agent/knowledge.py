"""Guideline knowledge base: CPIC recommendation text as searchable chunks (BM25)."""
import json
import re
from functools import lru_cache

from rank_bm25 import BM25Okapi

from engine import db


def tokenize(text):
    return re.findall(r"\*?[a-z0-9]+(?:[.:][0-9]+)?", text.lower())


def _score_labels():
    """Activity-score keys → phenotype names, so 'CYP2D6 0.0' is findable as 'poor metabolizer'."""
    rows = db.connect().execute(
        "SELECT gene, lookup_key, phenotype, COUNT(*) n FROM diplotypes "
        "WHERE activity_score IS NOT NULL GROUP BY 1, 2, 3 ORDER BY n DESC")
    labels = {}
    for r in rows:
        labels.setdefault((r["gene"], r["lookup_key"]), r["phenotype"])
    return labels


def _describe_lookup(lookup, labels):
    parts = []
    for gene, value in lookup.items():
        if value in ("No Result", "Any Result"):
            continue
        name = labels.get((gene, value))
        parts.append(f"{gene} {value}" + (f" ({name})" if name else ""))
    return "; ".join(parts) or "any genotype"


@lru_cache
def chunks():
    labels = _score_labels()
    out, seen = [], set()

    for g in db.connect().execute("SELECT id FROM guidelines"):
        guide = db.guideline(g["id"])
        cite = guide["citations"][0] if guide["citations"] else {}
        source = {"guideline": guide["name"].replace("Annotation of ", ""), "url": guide["url"],
                  "pmid": cite.get("pmid"), "title": cite.get("title"), "year": cite.get("year")}

        out.append({
            "id": f'{g["id"]}:overview',
            "drug": None,
            "text": f'{source["guideline"]}. Drugs: {", ".join(guide["drugs"])}. '
                    f'Genes: {", ".join(guide["genes"])}. Reference: {source["title"]} ({source["year"]}).',
            "source": source,
        })

        rows = db.connect().execute(
            "SELECT * FROM recommendations WHERE guideline_id = ?", (g["id"],))
        for r in rows:
            key = (g["id"], r["drug"], r["population"], r["text"])
            if key in seen:
                continue
            seen.add(key)
            implications = " ".join(json.loads(r["implications"]))
            out.append({
                "id": r["id"],
                "drug": r["drug"],
                "text": f'Drug: {r["drug"]}. Genotype: {_describe_lookup(json.loads(r["lookup"]), labels)}. '
                        f'Population: {r["population"] or "general"}. Recommendation: {r["text"]} '
                        f'Implications: {implications} Strength: {r["strength"]}.',
                "source": source,
            })
    return out


@lru_cache
def _index():
    return BM25Okapi([tokenize(c["text"]) for c in chunks()])


def search(query, drug=None, k=5):
    scores = _index().get_scores(tokenize(query))
    ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    hits = []
    for i in ranked:
        c = chunks()[i]
        if scores[i] <= 0 or (drug and c["drug"] not in (drug.lower(), None)):
            continue
        hits.append({**c, "score": round(float(scores[i]), 2)})
        if len(hits) == k:
            break
    return hits

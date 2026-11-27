"""Step 1–2: turn raw genotype results into phenotypes."""
from engine import db


def resolve(genotype):
    """
    genotype: {"CYP2C19": "*1/*2", "HLA-B *57:01": "positive", ...}
    returns:  {gene: result} where result has phenotype + lookup_key (or alleles for HLA).
    """
    results = {}
    for key, value in genotype.items():
        if key.startswith("HLA-"):
            gene, allele = key.split()
            hla = results.setdefault(gene, {"gene": gene, "kind": "hla", "alleles": {}})
            hla["alleles"][allele] = value.lower()
            continue

        if key not in db.table_genes():
            # e.g. VKORC1: CPIC only needs to know it was tested
            results[key] = {"gene": key, "kind": "reported", "diplotype": value,
                            "phenotype": "Reported", "activity_score": None,
                            "lookup_key": None, "known": True}
            continue

        row = db.diplotype(key, value)
        results[key] = {
            "gene": key,
            "kind": "diplotype",
            "diplotype": value,
            "phenotype": row["phenotype"] if row else "Unknown diplotype",
            "activity_score": row["activity_score"] if row else None,
            "lookup_key": row["lookup_key"] if row else None,
            "known": row is not None,
        }
    return results


def describe(result):
    """Short human label, e.g. 'CYP2D6 *4/*4 → Poor Metabolizer (AS 0.0)'."""
    if result["kind"] == "hla":
        return ", ".join(f'{result["gene"]}{a} {s}' for a, s in result["alleles"].items())
    label = f'{result["gene"]} {result["diplotype"]} → {result["phenotype"]}'
    if result["activity_score"]:
        label += f' (AS {result["activity_score"]})'
    return label

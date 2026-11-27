"""Read-only access to the local CPIC database."""
import json
import sqlite3
from functools import lru_cache
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "pgx.db"


@lru_cache
def connect(path=DB_PATH):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    db.row_factory = sqlite3.Row
    return db


def meta():
    return {r["key"]: r["value"] for r in connect().execute("SELECT * FROM meta")}


def diplotype(gene, diplo):
    """Look up a diplotype in either allele order, e.g. '*2/*1' == '*1/*2'.
    Single-allele genes (MT-RNR1, G6PD in males) have no '/'."""
    a, _, b = diplo.partition("/")
    options = (f"{a}/{b}", f"{b}/{a}") if b else (a, a)
    row = connect().execute(
        "SELECT * FROM diplotypes WHERE gene = ? AND diplotype IN (?, ?)",
        (gene, *options),
    ).fetchone()
    return dict(row) if row else None


@lru_cache
def table_genes():
    """Genes with a CPIC diplotype → phenotype table."""
    return frozenset(r[0] for r in connect().execute("SELECT DISTINCT gene FROM diplotypes"))


@lru_cache
def lookup_genes():
    """Every gene CPIC recommendations refer to (adds e.g. VKORC1, CYP4F2 for warfarin)."""
    genes = set()
    for (lookup,) in connect().execute("SELECT DISTINCT lookup FROM recommendations"):
        genes.update(json.loads(lookup))
    return frozenset(genes)


def alleles(gene):
    rows = connect().execute("SELECT allele, function FROM alleles WHERE gene = ?", (gene,))
    return {r["allele"]: r["function"] for r in rows}


def genes_for_drug(drug):
    rows = connect().execute("SELECT gene FROM drug_genes WHERE drug = ?", (drug.lower(),))
    return [r["gene"] for r in rows]


def pgx_drugs():
    return [r[0] for r in connect().execute("SELECT DISTINCT drug FROM drug_genes ORDER BY drug")]


def guideline(guideline_id):
    row = connect().execute("SELECT * FROM guidelines WHERE id = ?", (guideline_id,)).fetchone()
    if not row:
        return None
    g = dict(row)
    for key in ("drugs", "genes", "citations"):
        g[key] = json.loads(g[key])
    return g


def recommendations(drug):
    rows = connect().execute("SELECT * FROM recommendations WHERE drug = ?", (drug.lower(),))
    out = []
    for r in rows:
        r = dict(r)
        r["lookup"] = json.loads(r["lookup"])
        r["implications"] = json.loads(r["implications"])
        out.append(r)
    return out

"""Build data/pgx.db from the raw CPIC files. Run after fetch_data.sh."""
import json
import re
import sqlite3
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "pgx.db"

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE alleles (
    gene TEXT, allele TEXT, function TEXT, activity_value TEXT,
    PRIMARY KEY (gene, allele)
);

CREATE TABLE diplotypes (
    gene TEXT, diplotype TEXT, phenotype TEXT, activity_score TEXT, lookup_key TEXT,
    PRIMARY KEY (gene, diplotype)
);

CREATE TABLE guidelines (
    id TEXT PRIMARY KEY, name TEXT, version INTEGER, url TEXT,
    drugs TEXT, genes TEXT, citations TEXT
);

CREATE TABLE recommendations (
    id TEXT PRIMARY KEY, guideline_id TEXT REFERENCES guidelines(id),
    drug TEXT, population TEXT, lookup TEXT, text TEXT, implications TEXT,
    strength TEXT, alternate_drug INTEGER, dosing_info INTEGER
);

CREATE TABLE drug_genes (drug TEXT, gene TEXT, guideline_id TEXT, PRIMARY KEY (drug, gene));

CREATE INDEX idx_rec_drug ON recommendations (drug);
"""


def strip_html(html):
    text = re.sub(r"<[^>]+>", " ", html or "")
    return re.sub(r"\s+", " ", unescape(text)).strip()


def load_phenotypes(db):
    for path in sorted((RAW / "phenotype").glob("*.json")):
        data = json.loads(path.read_text())
        gene = data["gene"]

        db.executemany(
            "INSERT OR IGNORE INTO alleles VALUES (?, ?, ?, ?)",
            [(gene, a["name"], a["functionValue"], a["activityValue"]) for a in data["namedAlleles"]],
        )
        db.executemany(
            "INSERT OR IGNORE INTO diplotypes VALUES (?, ?, ?, ?, ?)",
            [(gene, d["diplotype"], d["phenotype"], d["activityScore"], d["lookupkey"])
             for d in data["diplotypes"]],
        )


def load_guidelines(db):
    data = json.loads((RAW / "prescribing_guidance.json").read_text())

    for item in data["guidelines"]:
        g = item["guideline"]
        if g["source"] != "CPIC" or not item.get("recommendations"):
            continue

        drugs = [c["name"] for c in g["relatedChemicals"]]
        genes = [x["symbol"] for x in g["relatedGenes"]]
        citations = [{"pmid": c.get("pmid"), "title": c.get("title"), "year": c.get("year")}
                     for c in item.get("citations", [])]

        db.execute(
            "INSERT INTO guidelines VALUES (?, ?, ?, ?, ?, ?, ?)",
            (g["id"], g["name"], g["version"], item.get("url"),
             json.dumps(drugs), json.dumps(genes), json.dumps(citations)),
        )
        db.executemany(
            "INSERT OR IGNORE INTO drug_genes VALUES (?, ?, ?)",
            [(d, gene, g["id"]) for d in drugs for gene in genes],
        )

        for r in item["recommendations"]:
            lookup = r["lookupKey"][0] if r["lookupKey"] else {}
            strength = (r.get("classification") or {}).get("term")
            for chem in r["relatedChemicals"] or g["relatedChemicals"]:
                db.execute(
                    "INSERT OR IGNORE INTO recommendations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (f'{r["id"]}:{chem["name"]}', g["id"], chem["name"], r["population"],
                     json.dumps(lookup), strip_html(r["text"]["html"]), json.dumps(r["implications"]),
                     strength, int(bool(r.get("alternateDrugAvailable"))),
                     int(bool(r.get("dosingInformation")))),
                )


def main():
    DB.unlink(missing_ok=True)
    db = sqlite3.connect(DB)
    db.executescript(SCHEMA)

    load_phenotypes(db)
    load_guidelines(db)

    commit = (RAW / "SOURCE_COMMIT").read_text().split()
    db.executemany("INSERT INTO meta VALUES (?, ?)", [
        ("source", "CPIC via PharmCAT (github.com/PharmGKB/PharmCAT)"),
        ("source_commit", commit[0]),
        ("source_date", commit[1]),
        ("license", "CC BY-SA 4.0 — ClinPGx / CPIC"),
    ])
    db.commit()

    for table in ["alleles", "diplotypes", "guidelines", "recommendations", "drug_genes"]:
        print(f"{table:16} {db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]:>6}")
    db.close()


if __name__ == "__main__":
    main()

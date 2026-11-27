---
title: PGx Copilot
emoji: 🧬
colorFrom: red
colorTo: gray
sdk: docker
app_port: 8000
pinned: false
short_description: Pharmacogenomic medication review with CPIC guidelines
---

# PGx Copilot

**A glass-box pharmacogenomics decision-support agent.** Give it a patient's genotype and
medication list; it flags drug–gene risks, returns the exact CPIC recommendation with its
evidence strength and source, explains it in plain English, and answers follow-up questions —
without the language model ever deciding a recommendation.

> Decision support for clinician review only. Synthetic data only. Not a medical device.

![demo](docs/web-demo.gif)

## Results

Full output: [`eval/results.md`](eval/results.md). Re-run with `python eval/run_eval.py`.

| Check | Result |
|---|---|
| Clinical gold standard — 55 hand-written cases, 17 genes, 33 drugs | **100%** |
| Missed actionable interactions | **0** |
| Agreement with PharmCAT (independent implementation) — recommendations | **142 / 142** |
| Agreement with PharmCAT — phenotypes | **17 / 17** |
| Every CPIC recommendation reproduced from a constructed genotype | **2,046 / 2,046** |
| Verifier: injected errors caught (8 error types × 200 reports) | **100%**, 0% false positives |
| Retrieval recall@5 (exact CPIC passage) | **97.9%** |

What these numbers do and don't show is under [Limitations](#limitations).

## How it works

```mermaid
flowchart LR
    A[FHIR / PharmCAT / JSON] --> B[Phenotype<br/>CPIC tables]
    B --> C[Match recommendation<br/>gene keys + clinical context]
    C --> D[Findings<br/>action · strength · source]
    D --> E[LLM writes report]
    E --> F{Verifier}
    F -- pass --> G[LLM report]
    F -- fail --> H[Template report<br/>+ reasons]
    D --> I[Chat agent]
    I <-- tools --> J[get_recommendation<br/>search_guidelines<br/>get_phenotype]
    subgraph Deterministic — no LLM
      B
      C
      D
    end
```

1. **Phenotype** — diplotype → phenotype / activity score from the CPIC tables.
2. **Match** — a recommendation applies when every gene in its CPIC lookup key matches
   (exact key, `Any Result`, `No Result`, or HLA allele positive/negative). Where CPIC splits
   advice by context (clopidogrel indication, carbamazepine new vs established, age), that picks the branch.
3. **Action** — labelled from CPIC's own wording:

| Action | Meaning |
|---|---|
| `CHANGE_DRUG` | CPIC's first instruction is avoid / use an alternative |
| `ADJUST_DOSE` | Dose change or careful titration |
| `USE_DOSING_ALGORITHM` | Warfarin — use a genotype-guided calculator |
| `INDETERMINATE` / `NO_RECOMMENDATION` | Phenotype unassigned / CPIC gives none |
| `STANDARD` | No change |

4. **Alerts never guess** — `missing_test`, `partial_test`, `unknown_diplotype`,
   `needs_context`, `no_match`.
5. **LLM** explains; the **verifier** rejects text that invents a dose, PMID or citation,
   drops a flagged drug, brings in an unrelated drug, or contradicts the engine
   (sentence-level: "continue X" when X must change, "halve X" when X is fine).

## Quick start

```bash
pip install -r requirements-dev.txt
./scripts/fetch_data.sh && python scripts/build_db.py   # CPIC data, pinned version
uvicorn backend.main:app        # website: localhost:8000, app: localhost:8000/app
```

The original Streamlit prototype still works: `streamlit run ui/app.py`.

Optional language model (local, private):

```bash
ollama pull qwen2.5:7b        # then reload the app
```

Any OpenAI-compatible API also works:
`PGX_LLM_URL=https://api.openai.com/v1 PGX_LLM_MODEL=gpt-4o-mini PGX_LLM_KEY=sk-...`

Without a model, everything works except chat; reports use the template.

### Docker

```bash
docker compose up --build
docker compose exec ollama ollama pull qwen2.5:7b    # first run only
```
Website on `:8000`, app on `:8000/app`, API docs at `/docs`, Ollama on `:11434`.

## The app

| | |
|---|---|
| ![dark](docs/web-dark.png) | ![ask](docs/web-ask.png) |
| Light and dark themes | Chat shows every tool call |

- **Interactive DNA helix** — each glossy bead is one of the patient's tested genes, coloured by
  its effect (red: change a drug, amber: adjust a dose, green: fine, pearl: no medicine affected).
  Drag to turn it, hover a bead to read it, click to open the gene. Genes that change a
  medicine pulse; nothing else moves unless you act.
- **Medicine drawer** — CPIC recommendation, why, what it's based on, evidence strength and
  source, plus **what if**: change the genotype or the reason it's prescribed and compare the
  advice side by side.
- **Genes** — alleles coloured by function, and a marker that slides to the patient's place on
  the poor → ultrarapid scale.
- **Report** — readable review with one-page PDF and data export.
- **Upload** — drag in a FHIR bundle, PharmCAT output or patient JSON, then add medicines.
- Light/dark themes, keyboard focus, reduced-motion support, mobile layout with a bottom nav.

Built with plain HTML, CSS and JavaScript served by FastAPI — no build step. Type: Outfit (OFL).

- **Inputs** — FHIR R4/R5 Bundle, PharmCAT `report.tsv` / outside-call TSV / `phenotype.json`,
  patient JSON, or manual entry. From a VCF: run [PharmCAT](https://pharmcat.clinpgx.org) first.
- **Report** — one-page PDF and JSON export.
- **API** — `POST /analyse` (engine), `/report`, `/chat`; `GET /health`.
- **MCP server** — `python -m agent.mcp_server` exposes `analyse_patient`, `get_phenotype`,
  `get_recommendation`, `search_guidelines`, `check_missing_tests` to any MCP client.
- **Shareable links** — `?patient=SYN-0108`.

## Evaluation

`eval/run_eval.py` runs six checks; CI runs it with `--strict` and fails on any regression.

1. **Gold standard** — 55 cases written from CPIC clinical guidance, not from this code,
   including safety cases (untested gene, unknown allele, drug with no guideline).
2. **PharmCAT agreement** — PharmCAT's official example outputs, compared recommendation by recommendation.
3. **Coverage** — a genotype is built for every CPIC recommendation and the engine must return it.
4. **Retrieval** — can BM25 find the exact passage from "drug + genotype"?
5. **Verifier** — 8 kinds of error injected into 200 faithful reports.
6. **Agent vs plain LLM** (`--llm`) — the same 52 cases asked directly of the model, and
   how often the model's report passes verification.

## Limitations

- **The LLM comparison has not been run on a real model yet.** The harness is built and tested;
  run `python eval/run_eval.py --llm` with Ollama to fill in that table.
- **The verifier's 0% false-positive rate was measured on template-written reports**, which
  quote CPIC closely. A real model paraphrasing will be flagged more often; that failure is safe
  (template fallback) but lowers how often LLM text is used. Its checks are pattern-based, not
  semantic — a contradiction phrased in words it doesn't look for can get through.
- **Gold cases were written by the project author** from CPIC guidance; independent clinical
  review would strengthen them.
- **Star-allele calling from VCF is delegated to PharmCAT.** Warfarin is flagged for a dosing
  calculator, not dosed.
- **Retrieval is keyword (BM25) over CPIC recommendation text**, not full guideline papers.
- Synthetic patients; allele frequencies are approximate.

## Project layout

```
engine/    deterministic: db, phenotype, match, report, inputs
agent/     knowledge (BM25), tools, MCP server, LLM client, report, verifier, chat, PDF
backend/   FastAPI app (API + serves web app and website)
site/      public website (static, GitHub Pages ready)
web/       web app (HTML/CSS/JS, illustrations, fonts)
ui/        Streamlit prototype
eval/      gold cases, run_eval.py, results
scripts/   fetch_data (pinned), build_db, make_patients, make_fhir, demo, mock_llm
data/      synthetic patients, FHIR bundles, PharmCAT examples (pgx.db is built)
tests/     90 tests
```

## Data and licence

CPIC data via [ClinPGx](https://www.clinpgx.org) / [PharmCAT](https://github.com/PharmGKB/PharmCAT),
CC BY-SA 4.0, pinned to PharmCAT commit `8e6f81b` (CPIC data 2026-10-16).

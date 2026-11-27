"""Clinician report: engine findings → LLM narrative → verified, or template fallback."""
import json

from agent import knowledge
from agent.verify import ACTIONABLE, verify
from engine.report import analyse

LABELS = {
    "CHANGE_DRUG": "Change drug",
    "ADJUST_DOSE": "Adjust dose",
    "USE_DOSING_ALGORITHM": "Use genotype-guided dosing",
    "INDETERMINATE": "Indeterminate",
    "NO_RECOMMENDATION": "No CPIC recommendation",
    "STANDARD": "No change",
}

SYSTEM = """You are a clinical pharmacogenomics assistant writing a short report for a clinician.

Rules:
- Use ONLY the findings and sources provided. Never change an action.
- Do not add any drug, dose, number or reference that is not in the sources.
- Cite every recommendation with its source number, e.g. [1].
- Plain English. Under 300 words. No preamble.

Structure (markdown):
### Summary
### Action needed
### No change needed
### Gaps and alerts"""


def _sources(analysis):
    """One numbered source per guideline used, plus the passages shown to the LLM."""
    sources, index = [], {}
    for f in analysis["findings"]:
        name = f["source"]["name"]
        if name not in index:
            cite = f["source"]["citations"][0] if f["source"]["citations"] else {}
            sources.append({"n": len(sources) + 1, "name": name, "url": f["source"]["url"],
                            "pmid": cite.get("pmid"), "title": cite.get("title"),
                            "year": cite.get("year"), "passages": []})
            index[name] = sources[-1]
        f["source_n"] = index[name]["n"]

        if f["action"] in ACTIONABLE:
            for hit in knowledge.search(f'{f["drug"]} alternative {f["recommendation"][:60]}', f["drug"], 2):
                if hit["source"]["guideline"] == name and hit["text"] not in index[name]["passages"]:
                    index[name]["passages"].append(hit["text"])
    return sources


def template_report(analysis, sources):
    lines = ["### Summary"]
    act = [f for f in analysis["findings"] if f["action"] in ACTIONABLE]
    rest = [f for f in analysis["findings"] if f["action"] not in ACTIONABLE]
    lines.append(f"{len(act)} medication(s) need attention, {len(rest)} need no change "
                 f"based on genotype.\n")

    lines.append("### Action needed")
    for f in act or []:
        why = " ".join(f["implications"])
        lines.append(f'- **{f["drug"].title()} — {LABELS[f["action"]]}** '
                     f'(CPIC strength: {f["strength"] or "n/a"}) [{f["source_n"]}]  \n'
                     f'  {f["recommendation"]}' + (f'  \n  *Why:* {why}' if why else ""))
    if not act:
        lines.append("- None.")

    lines.append("\n### No change needed")
    for f in rest:
        lines.append(f'- {f["drug"].title()}: {LABELS[f["action"]]} [{f["source_n"]}]')
    if analysis["no_guideline"]:
        lines.append(f'- No pharmacogenomic guideline: {", ".join(analysis["no_guideline"])}')

    lines.append("\n### Gaps and alerts")
    for a in analysis["alerts"] or []:
        what = a.get("drug") or a.get("gene")
        extra = a.get("missing") or a.get("options") or a.get("diplotype") or ""
        extra = ", ".join(extra) if isinstance(extra, list) else extra
        lines.append(f'- {a["type"].replace("_", " ").capitalize()}: {what} — {extra}')
    if not analysis["alerts"]:
        lines.append("- None.")
    return "\n".join(lines)


def _footer(sources, analysis):
    lines = ["\n### Sources"]
    for s in sources:
        ref = f' PMID {s["pmid"]}' if s["pmid"] else ""
        lines.append(f'[{s["n"]}] {s["name"]}.{ref} {s["url"] or ""}')
    lines.append(f'\n*CPIC data version {analysis["data_version"]}. {analysis["disclaimer"]}*')
    return "\n".join(lines)


def llm_evidence(analysis, sources):
    """Exactly what the LLM is shown — and what its output is verified against."""
    return json.dumps({
        "phenotypes": analysis["phenotypes"],
        "findings": [{k: f[k] for k in ("drug", "action", "recommendation", "implications",
                                        "strength", "population", "source_n")}
                     for f in analysis["findings"]],
        "alerts": analysis["alerts"],
        "no_guideline": analysis["no_guideline"],
        "sources": [{k: s[k] for k in ("n", "name", "pmid", "passages")} for s in sources],
    }, ensure_ascii=False)


def write_report(patient, llm=None):
    analysis = analyse(patient)
    sources = _sources(analysis)
    result = {"analysis": analysis, "sources": sources, "generated_by": "template", "issues": []}

    if llm is not None:
        evidence = llm_evidence(analysis, sources)
        try:
            text = llm.chat([{"role": "system", "content": SYSTEM},
                             {"role": "user", "content": evidence}])["content"]
            issues = verify(text, analysis, evidence, n_sources=len(sources))
            if issues:
                result["issues"] = issues
            else:
                result.update(narrative=text + _footer(sources, analysis), generated_by="llm")
                return result
        except Exception as e:  # model down, timeout, bad response → still give a report
            result["issues"] = [f"LLM unavailable: {e}"]

    result["narrative"] = template_report(analysis, sources) + _footer(sources, analysis)
    return result

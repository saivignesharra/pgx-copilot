"""Guardrails: check LLM text against the engine output and the sources it was given.

The LLM may explain. It may not add drugs, doses, citations or change an action.
"""
import re

from engine import db

ACTIONABLE = {"CHANGE_DRUG", "ADJUST_DOSE", "USE_DOSING_ALGORITHM"}

DOSE = re.compile(r"(\d+(?:\.\d+)?)\s?(mg/kg|mg|%)", re.I)

# What a sentence claims about a drug.
KEEP = re.compile(r"\b(continue[sd]?|no change|safe to use|safely|standard (starting )?dos(e|ing)|as usual)\b")
CHANGE = re.compile(r"\b(avoid|alternative|switch|stop|not recommended|contraindicated|instead|"
                    r"half|halve|reduc\w*|lower|decreas\w*|increas\w*|double|higher)\b")
PMID = re.compile(r"\bPMID[:\s]*(\d{6,9})", re.I)
CITE = re.compile(r"\[(\d+)\]")


def verify(text, analysis, evidence, n_sources=None, full_report=True):
    """
    text:      LLM output
    analysis:  engine report (findings, medications seen)
    evidence:  all source text the LLM was shown (recommendations, passages, tool results)
    Returns a list of issues; empty means it passed.
    """
    issues = []
    lower = text.lower()
    evidence_lower = evidence.lower()

    for value, unit in DOSE.findall(text):
        if f"{value}{unit}".lower() not in evidence_lower.replace(" ", "") \
                and f"{value} {unit}".lower() not in evidence_lower:
            issues.append(f"dose/number not in sources: {value}{unit}")

    for pmid in PMID.findall(text):
        if pmid not in evidence:
            issues.append(f"PMID not in sources: {pmid}")

    if n_sources is not None:
        for n in CITE.findall(text):
            if not 1 <= int(n) <= n_sources:
                issues.append(f"citation [{n}] does not exist")

    findings = analysis.get("findings", [])
    for f in findings:
        drug = f["drug"]
        if full_report and f["action"] in ACTIONABLE and drug not in lower:
            issues.append(f"actionable drug not mentioned: {drug}")
        if f["action"] == "STANDARD" and re.search(rf"\bavoid (using )?{re.escape(drug)}\b", lower):
            issues.append(f"contradicts engine: says avoid {drug}, engine says standard")
            continue
        issues += _stance_issues(drug, f["action"], f["recommendation"].lower(), lower)

    patient_drugs = {f["drug"] for f in findings} | set(analysis.get("no_guideline", []))
    issues = list(dict.fromkeys(issues))
    for drug in db.pgx_drugs():
        if drug in patient_drugs or drug in evidence_lower:
            continue
        if re.search(rf"\b{re.escape(drug)}\b", lower):
            issues.append(f"drug not in patient list or sources: {drug}")

    return issues


def _stance_issues(drug, action, cpic_text, text):
    """Per sentence that names the drug: does its stance contradict the engine?
    Words that CPIC's own recommendation uses are allowed."""
    issues = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
        if not re.search(rf"\b{re.escape(drug)}\b", sentence):
            continue
        keeps = {m.group(0) for m in KEEP.finditer(sentence)} - _words_in(cpic_text, KEEP)
        changes = {m.group(1) for m in CHANGE.finditer(sentence)} - _words_in(cpic_text, CHANGE)
        if action in ACTIONABLE and keeps and not CHANGE.search(sentence):
            issues.append(f"contradicts engine: suggests continuing {drug} ({action})")
        if action == "STANDARD" and changes:
            issues.append(f"contradicts engine: suggests changing {drug} ({', '.join(sorted(changes))})")
    return issues


def _words_in(text, pattern):
    return {m.group(0) if pattern is KEEP else m.group(1) for m in pattern.finditer(text)}

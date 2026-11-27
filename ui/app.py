"""PGx Copilot web app.   Run:  streamlit run ui/app.py"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from agent import chat  # noqa: E402
from agent.llm import LLM  # noqa: E402
from agent.pdf import COLOURS, build_pdf  # noqa: E402
from agent.report import ACTIONABLE, LABELS, write_report  # noqa: E402
from engine import db, inputs  # noqa: E402

st.set_page_config(page_title="PGx Copilot", page_icon="🧬", layout="wide")

# Human-friendly names for CPIC's context codes.
CONTEXTS = {
    "clopidogrel": {"CVI ACS PCI": "Heart: ACS or stent (PCI)", "CVI non-ACS non-PCI": "Heart: other",
                    "NVI": "Neurovascular (stroke/TIA)"},
    "phenytoin": {"PHT naive": "Starting now", "PHT use >3mos": "Taking >3 months"},
    "fosphenytoin": {"PHT naive": "Starting now", "PHT use >3mos": "Taking >3 months"},
    "carbamazepine": {"CBZ naive": "Starting now", "CBZ use >3mos": "Taking >3 months",
                      "CBZ-no alternatives": "Starting, no alternatives"},
    "oxcarbazepine": {"OXC naive": "Starting now", "OXC use >3 mos": "Taking >3 months"},
}
CORE_GENES = ["CYP2C19", "CYP2D6", "CYP2C9", "SLCO1B1", "TPMT", "NUDT15", "DPYD"]


@st.cache_resource
def get_llm():
    return LLM()


@st.cache_data
def samples():
    return json.loads((ROOT / "data/patients/synthetic_patients.json").read_text())


@st.cache_data
def diplotype_options(gene):
    rows = db.connect().execute(
        "SELECT diplotype FROM diplotypes WHERE gene = ? ORDER BY length(diplotype), diplotype", (gene,))
    return [r[0] for r in rows]


def badge(action):
    return (f'<span style="background:{COLOURS[action]};color:white;padding:2px 8px;'
            f'border-radius:10px;font-size:0.8em;font-weight:600">{LABELS[action]}</span>')


# ---------------- sidebar: patient input ----------------

def medication_picker(existing=None, key="meds"):
    existing = existing or []
    names = st.multiselect("Medications", sorted(set(db.pgx_drugs()) | {m["name"] for m in existing}),
                           default=[m["name"] for m in existing], key=key)
    other = st.text_input("Other medications (comma separated)", key=f"{key}_other",
                          placeholder="paracetamol, metformin")
    old = {m["name"]: m.get("indication") for m in existing}
    meds = []
    for name in names + [x.strip().lower() for x in other.split(",") if x.strip()]:
        indication = old.get(name)
        if name in CONTEXTS:
            opts = CONTEXTS[name]
            keys = list(opts)
            indication = st.selectbox(f"Context for {name}", keys, format_func=opts.get,
                                      index=keys.index(indication) if indication in keys else 0,
                                      key=f"{key}_ctx_{name}")
        meds.append({"name": name, "indication": indication})
    return meds


def patient_from_sidebar():
    st.sidebar.title("🧬 PGx Copilot")
    source = st.sidebar.radio("Patient", ["Sample patient", "Upload file", "Enter manually"])

    with st.sidebar:
        if source == "Sample patient":
            ids = [p["id"] for p in samples()]
            wanted = st.query_params.get("patient", "SYN-0023")  # e.g. ?patient=SYN-0108
            pid = st.selectbox("Synthetic patient", ids, index=ids.index(wanted) if wanted in ids else 0)
            return next(p for p in samples() if p["id"] == pid)

        if source == "Upload file":
            f = st.file_uploader("FHIR Bundle, PharmCAT output, or patient JSON",
                                 type=["json", "tsv", "txt"])
            if not f:
                st.caption("Try a file from `data/fhir/` or `data/examples/`.")
                return None
            try:
                patient = inputs.load(f.name, f.getvalue())
            except (ValueError, json.JSONDecodeError, KeyError) as e:
                st.error(f"Couldn't read that file: {e}")
                return None
            patient.setdefault("id", Path(f.name).stem.split(".")[0])
            st.success(f"Loaded {len(patient['genotype'])} gene results, "
                       f"{len(patient['medications'])} medications")
            patient["age"] = st.number_input("Age", 0, 120, patient.get("age") or 50)
            patient["medications"] = medication_picker(patient["medications"], key="upload_meds")
            return patient

        genotype = {}
        st.caption("Genotype")
        for gene in CORE_GENES:
            opts = ["Not tested"] + diplotype_options(gene)
            default = "Reference/Reference" if gene == "DPYD" else "*1/*1"
            value = st.selectbox(gene, opts, index=opts.index(default) if default in opts else 0)
            if value != "Not tested":
                genotype[gene] = value
        for allele in ["*57:01", "*58:01", "*15:02"]:
            status = st.radio(f"HLA-B{allele}", ["Not tested", "negative", "positive"], horizontal=True)
            if status != "Not tested":
                genotype[f"HLA-B {allele}"] = status
        age = st.number_input("Age", 0, 120, 50)
        meds = medication_picker([{"name": "clopidogrel", "indication": "CVI ACS PCI"},
                                  {"name": "codeine", "indication": None}], key="manual_meds")
        return {"id": "MANUAL", "age": age, "genotype": genotype, "medications": meds}


# ---------------- main views ----------------

def show_findings(a):
    cols = st.columns(4)
    act = [f for f in a["findings"] if f["action"] in ACTIONABLE]
    cols[0].metric("Need attention", len(act))
    cols[1].metric("No change", sum(f["action"] == "STANDARD" for f in a["findings"]))
    cols[2].metric("Alerts", len(a["alerts"]))
    cols[3].metric("No PGx guideline", len(a["no_guideline"]))

    for al in a["alerts"]:
        what = al.get("drug") or al.get("gene")
        extra = al.get("missing") or al.get("options") or al.get("diplotype") or ""
        extra = ", ".join(extra) if isinstance(extra, list) else extra
        text = {
            "missing_test": f"**{what}** has a gene guideline but no result for: {extra}",
            "partial_test": f"**{what}** advice is based on partial results. Not tested: {extra}",
            "unknown_diplotype": f"**{what}** result `{extra}` isn't in the CPIC tables — not interpreted",
            "needs_context": f"**{what}** advice depends on clinical context: {extra}",
            "no_match": f"**{what}**: no CPIC recommendation matched these results",
        }[al["type"]]
        st.warning(text, icon="⚠️")

    for f in a["findings"]:
        with st.container(border=True):
            st.markdown(f'#### {f["drug"].title()} &nbsp; {badge(f["action"])}', unsafe_allow_html=True)
            st.write(f["recommendation"])
            st.caption(f'CPIC strength: {f["strength"] or "—"} · Population: {f["population"]}')
            with st.expander("Why — and where this comes from"):
                for line in f["implications"]:
                    st.write(f"• {line}")
                st.write("**Matched on:** " + ", ".join(f"{g} = {v}" for g, v in f["matched_on"].items()))
                src = f["source"]
                cite = src["citations"][0] if src["citations"] else {}
                st.markdown(f'**Source:** [{src["name"]}]({src["url"]})'
                            + (f' · PMID [{cite["pmid"]}](https://pubmed.ncbi.nlm.nih.gov/{cite["pmid"]}/)'
                               if cite.get("pmid") else ""))

    if a["no_guideline"]:
        st.caption("No pharmacogenomic guideline: " + ", ".join(a["no_guideline"]))


def show_report(patient, use_llm):
    llm = get_llm()
    key = json.dumps(patient, sort_keys=True) + str(use_llm)
    if st.session_state.get("report_key") != key:
        with st.spinner("Writing report…"):
            st.session_state.report = write_report(patient, llm if use_llm else None)
            st.session_state.report_key = key
    r = st.session_state.report

    if r["generated_by"] == "llm":
        st.success(f"Written by {llm.model} · passed verification", icon="✅")
    elif use_llm:
        st.info("LLM text failed verification or was unavailable — showing the template report.", icon="🛡️")
        with st.expander("Why it was rejected"):
            for issue in r["issues"]:
                st.write(f"• {issue}")

    c1, c2 = st.columns(2)
    c1.download_button("⬇️ Download PDF", build_pdf(r), file_name=f'pgx_{patient.get("id") or "report"}.pdf',
                       mime="application/pdf", use_container_width=True)
    c2.download_button("⬇️ Download JSON", json.dumps(r["analysis"], indent=2),
                       file_name=f'pgx_{patient.get("id") or "report"}.json', use_container_width=True)
    st.markdown(r["narrative"])


def show_chat(patient, llm_ok):
    if not llm_ok:
        st.info("Chat needs a language model. Start Ollama (`ollama pull qwen2.5:7b`) "
                "or set `PGX_LLM_URL`, then reload.", icon="💬")
        return

    key = json.dumps(patient, sort_keys=True)
    if st.session_state.get("chat_key") != key:
        st.session_state.chat_key, st.session_state.history, st.session_state.turns = key, [], []

    for t in st.session_state.turns:
        st.chat_message("user").write(t["q"])
        with st.chat_message("assistant"):
            st.write(t["answer"])
            for issue in t["issues"]:
                st.warning(f"Unverified: {issue}", icon="⚠️")
            if t["trace"]:
                with st.expander(f'{len(t["trace"])} tool call(s)'):
                    for call in t["trace"]:
                        st.code(f'{call["tool"]}({json.dumps(call["args"])})', language="python")
                        st.json(call["result"], expanded=False)

    q = st.chat_input("e.g. What if CYP2C19 were *1/*1?  What are the alternatives to codeine?")
    if q:
        with st.spinner("Thinking…"):
            out = chat.ask(q, patient, get_llm(), st.session_state.history)
        st.session_state.history += [{"role": "user", "content": q},
                                     {"role": "assistant", "content": out["answer"]}]
        st.session_state.turns.append({"q": q, **out})
        st.rerun()


def main():
    patient = patient_from_sidebar()
    llm_ok = get_llm().available()
    with st.sidebar:
        st.divider()
        st.caption(f'LLM: `{get_llm().model}` — {"🟢 connected" if llm_ok else "⚪ offline"}')
        use_llm = st.toggle("Use LLM for report", value=llm_ok, disabled=not llm_ok)
        st.caption(f'CPIC data {db.meta()["source_date"]}')

    if not patient:
        st.title("Pharmacogenomic medication review")
        st.write("Load a patient from the sidebar.")
        return

    from engine.report import analyse
    a = analyse(patient)

    st.title(f'Patient {patient.get("id") or ""}')
    st.caption(" · ".join(x for x in [f'Age {patient["age"]}' if patient.get("age") else "",
                                      patient.get("sex") or ""] if x)
               + " — decision support for clinician review only")

    tabs = st.tabs(["Findings", "Report", "Ask", "Genotype"])
    with tabs[0]:
        show_findings(a)
    with tabs[1]:
        show_report(patient, use_llm)
    with tabs[2]:
        show_chat(patient, llm_ok)
    with tabs[3]:
        st.table([{"Gene": g, "Result": line} for g, line in a["phenotypes"].items()])


main()

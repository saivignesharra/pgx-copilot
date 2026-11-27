"""Agent-layer tests. A scripted FakeLLM stands in for the real model."""
import asyncio
import json

from fastapi.testclient import TestClient
from mcp import Client

from agent import knowledge, tools
from agent.chat import ask
from agent.mcp_server import mcp
from agent.report import write_report
from agent.verify import verify
from backend.main import app
from engine.report import analyse

PATIENT = {
    "id": "T1", "age": 60,
    "genotype": {"CYP2C19": "*2/*2", "CYP2D6": "*4/*4", "TPMT": "*1/*1", "NUDT15": "*1/*1"},
    "medications": [{"name": "clopidogrel", "indication": "CVI ACS PCI"},
                    {"name": "codeine"}, {"name": "azathioprine"}, {"name": "paracetamol"}],
}

GOOD = """### Summary
Two drugs need attention.
### Action needed
- Clopidogrel: avoid; use prasugrel or ticagrelor if no contraindication [1].
- Codeine: avoid due to diminished analgesia [2].
### No change needed
- Azathioprine: standard starting dose [3].
### Gaps and alerts
- None."""


class FakeLLM:
    """Returns scripted messages in order."""
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, messages, tools=None):
        self.calls.append(messages)
        reply = self.replies.pop(0)
        return reply if isinstance(reply, dict) else {"content": reply}


# ---------- retrieval ----------

def test_search_finds_the_right_guideline():
    hits = knowledge.search("codeine poor metabolizer", k=3)
    assert hits[0]["drug"] == "codeine"
    assert "Poor Metabolizer" in hits[0]["text"]


def test_search_drug_filter():
    hits = knowledge.search("alternative", drug="simvastatin", k=5)
    assert hits and all(h["drug"] in ("simvastatin", None) for h in hits)


# ---------- verifier ----------

def test_verifier_passes_faithful_text():
    analysis = analyse(PATIENT)
    evidence = json.dumps(analysis)
    assert verify(GOOD, analysis, evidence, n_sources=3) == []


def test_verifier_catches_invented_dose():
    analysis = analyse(PATIENT)
    issues = verify(GOOD + "\nGive codeine 15 mg.", analysis, json.dumps(analysis), 3)
    assert any("15mg" in i for i in issues)


def test_verifier_catches_invented_pmid_and_citation():
    analysis = analyse(PATIENT)
    issues = verify(GOOD + " See PMID 12345678 [9].", analysis, json.dumps(analysis), 3)
    assert any("PMID" in i for i in issues)
    assert any("[9]" in i for i in issues)


def test_verifier_catches_missing_actionable_drug():
    analysis = analyse(PATIENT)
    issues = verify(GOOD.replace("Codeine", "It"), analysis, json.dumps(analysis), 3)
    assert "actionable drug not mentioned: codeine" in issues


def test_verifier_catches_contradiction():
    analysis = analyse(PATIENT)
    issues = verify(GOOD + "\nAvoid azathioprine.", analysis, json.dumps(analysis), 3)
    assert any("contradicts engine" in i for i in issues)


def test_verifier_catches_reversed_action():
    analysis = analyse(PATIENT)
    issues = verify(GOOD + "\nClopidogrel can be continued at the standard dose.",
                    analysis, json.dumps(analysis), 3)
    assert any("suggests continuing clopidogrel" in i for i in issues)


def test_verifier_catches_vague_dose_change():
    analysis = analyse(PATIENT)
    issues = verify(GOOD + "\nUse half the usual dose of azathioprine.", analysis, json.dumps(analysis), 3)
    assert any("suggests changing azathioprine" in i for i in issues)


def test_verifier_allows_cpic_own_wording():
    """'adjust doses' appears in CPIC's azathioprine text, so it isn't a contradiction."""
    analysis = analyse(PATIENT)
    text = GOOD + "\nAzathioprine: standard starting dose; adjust doses based on disease-specific guidelines [3]."
    assert verify(text, analysis, json.dumps(analysis), 3) == []


def test_verifier_catches_unrelated_drug():
    analysis = analyse(PATIENT)
    issues = verify(GOOD + "\nConsider switching to tamoxifen.", analysis, json.dumps(analysis), 3)
    assert any("tamoxifen" in i for i in issues)


# ---------- report ----------

def test_report_without_llm_uses_template():
    r = write_report(PATIENT)
    assert r["generated_by"] == "template"
    assert "Clopidogrel — Change drug" in r["narrative"]
    assert "PMID" in r["narrative"]


def test_report_uses_llm_when_faithful():
    r = write_report(PATIENT, FakeLLM(GOOD))
    assert r["generated_by"] == "llm"
    assert r["narrative"].startswith("### Summary")
    assert "### Sources" in r["narrative"]


def test_report_falls_back_when_llm_hallucinates():
    r = write_report(PATIENT, FakeLLM(GOOD + "\nUse codeine 30 mg instead."))
    assert r["generated_by"] == "template"
    assert r["issues"]


def test_report_survives_llm_failure():
    class Broken:
        def chat(self, *a, **k):
            raise ConnectionError("down")
    r = write_report(PATIENT, Broken())
    assert r["generated_by"] == "template"
    assert "LLM unavailable" in r["issues"][0]


# ---------- chat ----------

def test_chat_runs_tool_and_answers():
    tool_call = {"content": "", "tool_calls": [{"id": "1", "function": {
        "name": "get_recommendation",
        "arguments": {"drug": "clopidogrel", "genotype": {"CYP2C19": "*1/*1"},
                      "indication": "CVI ACS PCI"}}}]}
    final = "If CYP2C19 were *1/*1, CPIC advises clopidogrel at standard dose (75 mg/day)."
    llm = FakeLLM(tool_call, final)

    out = ask("What if this patient were CYP2C19 *1/*1?", PATIENT, llm)

    assert out["answer"] == final
    assert out["trace"][0]["tool"] == "get_recommendation"
    assert out["trace"][0]["result"]["recommendations"][0]["action"] == "STANDARD"
    assert out["issues"] == []
    assert llm.calls[1][-1]["role"] == "tool"


def test_chat_flags_unsupported_numbers():
    out = ask("Dose?", PATIENT, FakeLLM("Give 200 mg of clopidogrel."))
    assert any("200mg" in i for i in out["issues"])


def test_chat_handles_unknown_tool():
    bad = {"content": "", "tool_calls": [{"id": "1", "function": {"name": "nope", "arguments": {}}}]}
    out = ask("x", PATIENT, FakeLLM(bad, "Sorry."))
    assert "error" in out["trace"][0]["result"]


# ---------- MCP ----------

def test_mcp_server_lists_and_calls_tools():
    async def run():
        async with Client(mcp) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            res = await c.call_tool("get_recommendation",
                                    {"drug": "codeine", "genotype": {"CYP2D6": "*4/*4"}})
            return names, json.loads(res.content[0].text)

    names, rec = asyncio.run(run())
    assert names == {"analyse_patient", "get_phenotype", "get_recommendation",
                     "search_guidelines", "check_missing_tests"}
    assert rec["recommendations"][0]["action"] == "CHANGE_DRUG"


def test_check_missing_tests_tool():
    assert tools.check_missing_tests(["capecitabine", "paracetamol"], {"CYP2D6": "*1/*1"}) == \
        [{"drug": "capecitabine", "missing": ["DPYD"]}]


# ---------- API ----------

def test_api_analyse_and_report():
    client = TestClient(app)
    r = client.post("/analyse", json=PATIENT)
    assert r.status_code == 200
    assert r.json()["findings"][0]["action"] == "CHANGE_DRUG"

    r = client.post("/report?use_llm=false", json=PATIENT)
    assert r.json()["generated_by"] == "template"


def test_api_chat_without_llm_returns_503():
    r = TestClient(app).post("/chat", json={"patient": PATIENT, "question": "why?"})
    assert r.status_code == 503

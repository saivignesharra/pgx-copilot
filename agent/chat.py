"""Follow-up questions about a patient, answered with tools. Every tool call is returned (glass box)."""
import json

from agent import tools
from agent.verify import verify
from engine.report import analyse

SYSTEM = """You are a pharmacogenomics assistant helping a clinician understand a patient's report.

Rules:
- The engine findings below are final. Never contradict or change them.
- For anything not in the findings, call a tool. Use get_recommendation for "what if" questions.
- Only state doses, numbers and references that appear in the findings or tool results.
- Name the CPIC guideline you rely on. If the evidence doesn't cover it, say so.
- You support decisions; you do not prescribe. Be brief and plain.

Patient findings:
{findings}"""

MAX_ROUNDS = 4


def _summary(analysis):
    return json.dumps({
        "phenotypes": analysis["phenotypes"],
        "findings": [{k: f[k] for k in ("drug", "action", "recommendation", "strength", "population")}
                     | {"source": f["source"]["name"]} for f in analysis["findings"]],
        "alerts": analysis["alerts"],
    }, ensure_ascii=False)


def ask(question, patient, llm, history=None):
    analysis = analyse(patient)
    summary = _summary(analysis)
    messages = [{"role": "system", "content": SYSTEM.format(findings=summary)},
                *(history or []), {"role": "user", "content": question}]
    trace, evidence = [], [summary]

    for _ in range(MAX_ROUNDS):
        msg = llm.chat(messages, tools=tools.SPECS)
        calls = msg.get("tool_calls") or []
        if not calls:
            answer = msg["content"]
            issues = verify(answer, analysis, "\n".join(evidence), full_report=False)
            return {"answer": answer, "trace": trace, "issues": issues}

        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": [
            {**c, "function": {**c["function"], "arguments": json.dumps(c["function"]["arguments"])}}
            for c in calls]})
        for call in calls:
            name, args = call["function"]["name"], call["function"]["arguments"]
            fn = tools.REGISTRY.get(name)
            try:
                output = fn(**args) if fn else {"error": f"unknown tool {name}"}
            except TypeError as e:
                output = {"error": str(e)}
            text = json.dumps(output, ensure_ascii=False)[:4000]
            evidence.append(text)
            trace.append({"tool": name, "args": args, "result": output})
            messages.append({"role": "tool", "tool_call_id": call.get("id", name), "content": text})

    return {"answer": "I couldn't finish within the tool-call limit. Please narrow the question.",
            "trace": trace, "issues": ["max tool rounds reached"]}

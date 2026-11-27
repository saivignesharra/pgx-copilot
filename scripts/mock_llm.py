"""Tiny OpenAI-compatible server for offline demos and CI. Not a real model.

It answers report prompts with a faithful summary built from the findings it receives,
and answers chat by calling get_recommendation once.
Run:  uvicorn scripts.mock_llm:app --port 11500
Then: PGX_LLM_URL=http://localhost:11500/v1 uvicorn backend.main:app
"""
import json

from fastapi import FastAPI, Request

app = FastAPI()


@app.get("/v1/models")
def models():
    return {"data": [{"id": "mock"}]}


def reply(message):
    return {"choices": [{"message": message}]}


@app.post("/v1/chat/completions")
async def complete(req: Request):
    body = await req.json()
    messages = body["messages"]
    last = messages[-1]

    if body.get("tools"):
        if last["role"] == "tool":
            result = json.loads(last["content"])
            rec = result["recommendations"][0]
            return reply({"role": "assistant",
                          "content": f'{rec["source"]}: {rec["text"]} (action: {rec["action"]})'})
        return reply({"role": "assistant", "content": "", "tool_calls": [{
            "id": "call_1", "type": "function", "function": {
                "name": "get_recommendation",
                "arguments": json.dumps({"drug": "clopidogrel", "genotype": {"CYP2C19": "*1/*1"},
                                         "indication": "CVI ACS PCI"})}}]})

    if "Reply with exactly one of" in last["content"]:  # eval baseline: a naive model
        return reply({"role": "assistant", "content": "STANDARD"})

    data = json.loads(last["content"])
    lines = ["### Summary", f'{len(data["findings"])} medications reviewed.', "### Action needed"]
    lines += [f'- {f["drug"]}: {f["recommendation"]} [{f["source_n"]}]'
              for f in data["findings"] if f["action"] != "STANDARD"]
    lines += ["### No change needed"]
    lines += [f'- {f["drug"]} [{f["source_n"]}]' for f in data["findings"] if f["action"] == "STANDARD"]
    lines += ["### Gaps and alerts", f'- {len(data["alerts"])} alert(s).']
    return reply({"role": "assistant", "content": "\n".join(lines)})

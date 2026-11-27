# Deploying PGx Copilot

Two things go online:

| What | Where | Cost | Address you get |
|---|---|---|---|
| Website (`site/`) | GitHub Pages | Free | `https://<github-user>.github.io/pgx-copilot/` |
| App (FastAPI + web UI) | Hugging Face Spaces (Docker) | Free CPU | `https://huggingface.co/spaces/<hf-user>/pgx-copilot` |
| Chat model (optional) | Groq API | Free tier | used by the app, not visited |

Order: GitHub first (the code lives there), then the website, then the app.

---

## 1. Put the code on GitHub

1. Create an empty repository at github.com/new, named `pgx-copilot`, **Public**, no README.
2. In the inner `pgx-copilot` folder (the one with `web`, `api`, `site`):

```bash
git init
git add .
git commit -m "PGx Copilot"
git branch -M main
git remote add origin https://github.com/<github-user>/pgx-copilot.git
git push -u origin main
```

`data/raw/` and the built database are ignored on purpose; CI and Docker rebuild them from
the pinned CPIC data. The **Actions** tab then runs the tests and the evaluation.

## 2. Website → GitHub Pages

1. Repository → **Settings → Pages** → Source: **GitHub Actions**.
2. Actions → **Website** → **Run workflow** (it also runs on every change to `site/`).
3. The site appears at `https://<github-user>.github.io/pgx-copilot/` within a minute or two.

Faster alternative with no GitHub: drag the `site` folder onto app.netlify.com/drop.

## 3. App → Hugging Face Spaces

1. Sign up at huggingface.co, then **New Space**: name `pgx-copilot`, SDK **Docker**,
   template **Blank**, hardware **CPU basic (free)**, Public.
2. Push the same code to the Space (it reads the YAML block at the top of `README.md`:
   Docker, port 8000):

```bash
git remote add space https://huggingface.co/spaces/<hf-user>/pgx-copilot
git push space main
```

When asked for a password, use a Hugging Face **access token** with write permission
(Settings → Access Tokens), not your account password.

3. The Space builds the Docker image (a few minutes; it downloads the pinned CPIC data),
   then opens the app. Without a model, everything works except chat; reports use CPIC text.

## 4. Turn on chat (optional, free)

1. Create a key at console.groq.com/keys.
2. Space → **Settings → Variables and secrets**:

| Type | Name | Value |
|---|---|---|
| Secret | `PGX_LLM_KEY` | your Groq key |
| Variable | `PGX_LLM_URL` | `https://api.groq.com/openai/v1` |
| Variable | `PGX_LLM_MODEL` | a Groq model with tool calling, e.g. `llama-3.3-70b-versatile` |

3. The Space restarts; the status pill shows the model as connected.

Keep the key a **secret**, never in code. Free-tier rate limits cap usage, so a public demo
can't run up a bill, but heavy traffic will see "model didn't answer" until the limit resets.

The same three variables let you run the real-model evaluation locally:

```bash
set PGX_LLM_URL=https://api.groq.com/openai/v1
set PGX_LLM_MODEL=llama-3.3-70b-versatile
set PGX_LLM_KEY=<your key>
python eval/run_eval.py --llm
```

## 5. Link them together

Once the Space is live, add a "Try the live app" button to `site/index.html` pointing at the
Space address, commit, and push: the website redeploys itself.

## Updating later

```bash
git add . && git commit -m "Describe the change"
git push            # GitHub: tests, evaluation, website
git push space main # Hugging Face: rebuilds the app
```

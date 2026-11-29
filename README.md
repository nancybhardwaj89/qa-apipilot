# QA APIPilot

**From Postman collection to Jira bug, with QA in control.**

QA APIPilot is an AI agent for API testing. It drafts test assertions for your Postman collections, runs them, triages every failure and logs confirmed bugs in Jira, linked to their user stories. A QA engineer approves the work at two review gates, so nothing is saved to Postman or reported to Jira without human sign-off.

---

## Why it exists

API testing with tools like Postman, Newman or Playwright automates *running* tests well. The work around running them is still manual:

- writing assertions for every request,
- working out why each failure happened (real bug, wrong test, environment problem or bad test data),
- writing the Jira bug with evidence and linking it to the right story.

QA APIPilot uses an LLM for those repetitive steps and keeps the decisions with QA.

---

## How it works

```mermaid
flowchart LR
    A[Pick a Postman collection] --> B[AI drafts assertions<br/>grounded in a rules file]
    B --> C{Gate 1<br/>QA reviews}
    C -- approve / edit --> D[Save to Postman]
    C -- reject --> B
    D --> E[Run tests with Newman]
    E --> F[AI triages each failure]
    F --> G{Gate 2<br/>QA confirms}
    G -- bug --> H[Create Jira bug<br/>linked to its story]
    G -- not a bug --> I[Recorded with reason]
```

| Step | What happens |
|---|---|
| 1. Pick a collection | The dashboard lists your Postman workspaces and collections, and shows which ones have a rules file. |
| 2. Draft assertions | The agent reads each request and drafts `pm.test(...)` assertions. Every assertion must cite a rule from the collection's rules file, so the AI can't invent checks. |
| 3. Review (Gate 1) | QA approves, edits or rejects each assertion, with a reason for every change. Progress autosaves, and finished requests can be saved before the rest. |
| 4. Save to Postman | Approved assertions are written into each request's post-response script, between QA APIPilot markers. Your own scripts are kept, re-runs replace the block instead of duplicating it, and a backup is saved first. |
| 5. Run tests | Newman runs the collection against the environment you choose. Results show pass/fail per assertion, status codes, response times and the response body for failures. |
| 6. Confirm bugs (Gate 2) | The agent classifies each failure as **defect**, **bad assertion**, **environment**, **test data** or **inconclusive**, with a reason and confidence. QA decides: log a new bug, add evidence to an existing bug, or mark it not a bug. Confirmed bugs are created in Jira with repro steps and evidence, and linked to their story. |

You can also **review saved assertions** later: the agent loads what's already in Postman (no AI call), and QA keeps, edits or removes individual assertions.

---

## Features

- **Grounded generation:** assertions come from a per-collection rules file (the source of truth), not from guesswork.
- **Human-in-the-loop:** two review gates built with LangGraph `interrupt()` and SQLite checkpoints, so a review can pause for hours and resume where it left off.
- **Safe write-back:** latest collection fetched before writing, JSON backup on every save, only reviewed requests touched.
- **Failure triage:** five categories with evidence, so wrong tests and environment problems don't become false bugs.
- **Jira integration:** bugs created with steps, expected vs actual, request and response; linked to their story with a "Relates" link; duplicates detected and updated with a comment instead of re-created.
- **Secret masking:** passwords, tokens and auth headers are redacted before anything reaches the LLM or the traces.
- **Observability and evaluation:** every run is traced in LangSmith, and the triage step is evaluated against a labelled test suite.

---

## Tech stack

| Area | Technology |
|---|---|
| Agent orchestration | Python, LangGraph (interrupts + SQLite checkpointer), LangChain |
| LLM | Groq (`openai/gpt-oss-120b`), Pydantic structured output |
| Backend | FastAPI, SQLite |
| Frontend | React, Vite, React Router |
| API testing | Postman API, Newman |
| Defect tracking | Jira Cloud REST API |
| Observability and evals | LangSmith (tracing, datasets, experiments) |
| Deployment | Docker Compose, Caddy (HTTPS + basic auth), AWS EC2 |

---

## Project structure

```
qa-apipilot/
├── api/main.py                # FastAPI backend: collections, runs, reviews, test runs, triage
├── graph/
│   ├── state.py               # Graph state and models
│   ├── build_graph.py         # Assertion graph: load → parse → draft/load saved → review → write back
│   ├── load_node.py           # Fetch collection and rules
│   ├── parse_node.py          # Parse requests, mask secrets
│   ├── generate_node.py       # LLM drafts assertions
│   ├── load_saved_node.py     # Load assertions already in Postman (review mode)
│   ├── review_node.py         # Gate 1 (interrupt)
│   ├── writeback_node.py      # Save to Postman with backup
│   └── bug_graph.py           # Triage → Gate 2 → Jira
├── integrations/
│   ├── newman_runner.py       # Run collections, parse reports
│   └── jira_client.py         # Create bugs, link stories, find duplicates
├── dashboard/db.py            # SQLite storage for runs, progress, test runs, bugs
├── rules/                     # One rules YAML per collection
├── evals/                     # LangSmith datasets and experiments
├── tools/                     # Reset and helper scripts
├── frontend/                  # React + Vite app (Dockerfile + Caddyfile for deployment)
├── Dockerfile                 # Backend image (Python + Node + Newman)
└── docker-compose.yml
```

---

## Getting started (local)

### Prerequisites

- Python 3.10+ and Node.js 18+
- Newman: `npm install -g newman`
- A Postman API key, a Groq API key, a Jira Cloud site with an API token, and (optionally) a LangSmith API key

### 1. Clone and install

```bash
git clone https://github.com/nancybhardwaj89/qa-apipilot.git
cd qa-apipilot

python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt

cd frontend && npm install && cd ..
```

### 2. Configure `.env`

Copy `.env.example` to `.env` and fill in your values. Never commit `.env`.

| Variable | Purpose |
|---|---|
| `POSTMAN_API_KEY` | Read collections and write approved assertions |
| `COLLECTION_UID` | Default collection (used by the reset tool) |
| `GROQ_API_KEY`, `GROQ_MODEL` | LLM for drafting and triage |
| `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, `JIRA_PROJECT_KEY` | Bug creation and story links |
| `WRITEBACK_MODE` | Optional: `copy` writes to a separate "[QA APIPilot]" collection instead of the original |
| `LANGSMITH_API_KEY`, `LANGSMITH_TRACING=true`, `LANGSMITH_PROJECT` | Optional: tracing and evals |
| `LANGSMITH_ENDPOINT` | Optional: set for non-US LangSmith regions (e.g. `https://apac.api.smith.langchain.com`) |

### 3. Add a rules file

Create `rules/<your_collection>.yaml`. The `collection` key must match the Postman collection name:

```yaml
collection: RestFul APIs
global:
  max_response_time_ms: 2000
  content_type: application/json

requests:
  Update Booking:
    jira_story: RB-4          # bugs on this request are linked to this story
    expect_status: 200
    auth_required: true
    rules:
      - Response reflects all updated fields
      - Non-existent id should return 404
```

### 4. Run

```bash
# Terminal 1: backend
uvicorn api.main:app --reload --port 8000

# Terminal 2: frontend
cd frontend
npm run dev
```

Open http://localhost:5173. API docs are at http://localhost:8000/docs.
If port 8000 is in use, start the backend on another port and update the proxy in `frontend/vite.config.js`.

---

## Evaluation with LangSmith

The triage step is tested like any other software: a labelled dataset, an experiment and an evaluator.

- **Dataset:** 13 hand-labelled failed API tests (`evals/triage_seed.py`) covering real defects, wrong assertions, environment problems, test-data problems and unclear cases. Each case has the inputs the AI sees and the expected answer, which it never sees.
- **Experiment:** each case runs 3 times, because LLM answers vary between runs.
- **Evaluator:** a code check scores 1 if the agent's category is an accepted answer, otherwise 0. Summary metrics include accuracy and false-bug rate.

**Current result:** 87% triage accuracy across 39 runs, at about one US cent per full run.

```bash
python evals/run_triage_eval.py --dataset-only   # upload the dataset
python evals/run_triage_eval.py                  # run an experiment (3 repetitions)
python evals/sync_dataset.py                     # update edited cases in place
```

Re-run the experiment after any prompt, model or code change and compare it with the previous one in LangSmith.

---

## Deployment

The app runs on a single server with Docker Compose: a backend container (FastAPI, LangGraph, Newman) and a web container (Caddy serving the React build, proxying `/api`, with automatic HTTPS and password protection).

```bash
cp .env.example .env              # fill in keys
cp caddy.env.example caddy.env    # domain, user, password hash
docker run --rm caddy:2 caddy hash-password --plaintext 'your-password'
docker compose up -d --build
```

Persistent data (database, rules, backups) lives in `./data`.

---

## Utilities

| Command | What it does |
|---|---|
| `python tools/reset_all.py` | Removes QA APIPilot assertions from the collection, deletes the bugs it created in Jira (stories are kept) and clears the app's history |

---

## Security notes

- Secrets stay in `.env` and are never committed or sent to the LLM.
- Request and response data is masked before it reaches Groq or LangSmith.
- Run tests against test environments only: collections can create, change and delete data.
- The deployed app sits behind HTTPS and a password, since it can edit Postman collections and create Jira issues.

---

## Roadmap

- LLM-as-judge evaluation for assertion drafting
- Run the eval suite in CI as a regression gate
- Human feedback from both review gates logged to LangSmith
- Online evaluators on live traces

---

## Author

**Nancy Bhardwaj**, Lead QA Engineer and Test Automation Architect
[LinkedIn](https://www.linkedin.com/in/nancy-bhardwaj/)

import os
import re
import json
import glob
import time
import uuid
from collections import Counter
from typing import Literal, Optional

from dotenv import load_dotenv
load_dotenv()  # before importing the graph (Groq client reads env at import)

import yaml
import requests
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from langgraph.types import Command

from graph.build_graph import build_graph
from dashboard import db
from integrations import newman_runner, jira_client
from graph.bug_graph import build_bug_graph

app = FastAPI(title="QA APIPilot API",
              description="From Postman collection to Jira bug, with QA in control.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],   # Vite dev server
    allow_methods=["*"],
    allow_headers=["*"],
)

graph = build_graph()
bug_graph = build_bug_graph()
db.init()
if os.getenv("COLLECTION_UID") and os.getenv("WORKING_COPY_UID") and not db.get_copy(os.getenv("COLLECTION_UID")):
    db.save_copy(os.getenv("COLLECTION_UID"), os.getenv("WORKING_COPY_UID"))


# ------------------------------------------------------------------ helpers
_cache = {}
CACHE_SECONDS = 300
POSTMAN = "https://api.getpostman.com"


def _postman_get(path):
    r = requests.get(f"{POSTMAN}{path}", headers={"X-Api-Key": os.getenv("POSTMAN_API_KEY")}, timeout=30)
    r.raise_for_status()
    return r.json()


def _cached(key, loader):
    hit = _cache.get(key)
    if not hit or time.time() - hit["at"] > CACHE_SECONDS:
        _cache[key] = {"at": time.time(), "data": loader()}
    return _cache[key]["data"]


def fetch_workspaces():
    return _cached("workspaces", lambda: _postman_get("/workspaces")["workspaces"])


def fetch_collections(workspace_id=None):
    """Postman collections (optionally for one workspace), cached 5 min. Working copies are hidden."""
    path = f"/collections?workspace={workspace_id}" if workspace_id else "/collections"
    data = _cached(f"collections:{workspace_id or 'all'}", lambda: _postman_get(path)["collections"])
    return [c for c in data if not c["name"].endswith("[QA APIPilot]")]


def rules_map():
    """Collection name -> rules file, using the `collection:` key in each rules YAML."""
    mapping = {}
    for path in glob.glob(os.path.join("rules", "*.yaml")):
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
        except yaml.YAMLError:
            continue
        if data.get("collection"):
            mapping[data["collection"]] = path
    return mapping


def cfg(thread_id):
    return {"configurable": {"thread_id": thread_id}}


def get_run_or_404(thread_id):
    run = next((r for r in db.all_runs() if r["thread_id"] == thread_id), None)
    if not run:
        raise HTTPException(404, "Run not found")
    return run


# ------------------------------------------------------------------ workspaces
@app.get("/api/workspaces")
def list_workspaces():
    return [{"id": w["id"], "name": w["name"], "type": w.get("type", ""),
             "visibility": w.get("visibility", "")} for w in fetch_workspaces()]


# ------------------------------------------------------------------ collections
@app.get("/api/collections")
def list_collections(workspace: Optional[str] = None):
    latest, rules, tests = db.latest_runs(), rules_map(), db.latest_test_runs()
    out = []
    for c in fetch_collections(workspace):
        run = latest.get(c["uid"], {})
        out.append({
            "uid": c["uid"],
            "name": c["name"],
            "updated_at": c["updatedAt"],
            "rules_file": rules.get(c["name"]),
            "status": run.get("status", "not_tested"),
            "last_run": run or None,
            "last_test": tests.get(c["uid"]),
        })
    return out


# ------------------------------------------------------------------ runs
class StartRun(BaseModel):
    collection_uid: str
    workspace_id: Optional[str] = None
    mode: Literal["draft", "audit"] = "draft"   # audit = review assertions already saved in Postman


def _generate(thread_id, uid, rules_path, workspace_id, mode):
    """Runs in the background: load -> parse -> (generate | load_saved), then pauses at Gate 1."""
    try:
        graph.invoke({"mode": mode, "collection_uid": uid, "rules_path": rules_path or "",
                      "workspace_id": workspace_id or "",
                      "working_copy_uid": db.get_copy(uid) or ""}, cfg(thread_id))
        db.update_run(thread_id, status="pending_review")
    except Exception as e:
        print(f"[run {thread_id}] failed: {e}")
        db.update_run(thread_id, status="failed")


@app.post("/api/runs", status_code=202)
def start_run(body: StartRun, background: BackgroundTasks):
    coll = next((c for c in fetch_collections(body.workspace_id) if c["uid"] == body.collection_uid), None)
    if not coll:
        raise HTTPException(404, "Collection not found in Postman")
    rules_path = rules_map().get(coll["name"])
    if body.mode == "draft" and not rules_path:
        raise HTTPException(400, f'No rules file for "{coll["name"]}". Add one to rules/ first.')
    if db.latest_runs().get(coll["uid"], {}).get("status") in ("generating", "pending_review", "save_failed"):
        raise HTTPException(409, "This collection has an unfinished run. Finish or retry it first.")

    thread_id = str(uuid.uuid4())
    db.create_run(thread_id, coll["uid"], coll["name"], body.mode)
    background.add_task(_generate, thread_id, coll["uid"], rules_path, body.workspace_id, body.mode)
    return {"thread_id": thread_id, "status": "generating", "mode": body.mode}


@app.post("/api/runs/{thread_id}/cancel")
def cancel_run(thread_id: str):
    """Discard a review that hasn't been saved. Nothing in Postman changes."""
    run = get_run_or_404(thread_id)
    if run["status"] not in ("pending_review", "save_failed", "failed"):
        raise HTTPException(409, "Only unsaved reviews can be discarded.")
    db.update_run(thread_id, status="cancelled")
    db.delete_draft(thread_id)
    return {"status": "cancelled"}


@app.get("/api/runs")
def list_runs(status: Optional[str] = None):
    return db.runs_with_status(status) if status else db.all_runs()


@app.get("/api/runs/{thread_id}")
def get_run(thread_id: str):
    return get_run_or_404(thread_id)


# ------------------------------------------------------------------ Gate 1 review
@app.get("/api/runs/{thread_id}/review")
def get_review(thread_id: str):
    run = get_run_or_404(thread_id)
    snap = graph.get_state(cfg(thread_id))
    payload = next((t.interrupts[0].value for t in snap.tasks if t.interrupts), None)
    if not payload:
        # Review was submitted but writing to Postman failed: decisions are kept in the checkpoint
        if "writeback" in (snap.next or ()):
            if run["status"] != "save_failed":
                db.update_run(thread_id, status="save_failed")
                run = get_run_or_404(thread_id)
            error = next((t.error for t in snap.tasks if getattr(t, "error", None)), None)
            return {"run": run, "save_failed": True, "error": str(error) if error else None,
                    "write_mode": os.getenv("WRITEBACK_MODE", "original").lower()}
        raise HTTPException(409, "This run is not waiting for review.")

    requests_by_id = {r["id"]: r for r in snap.values.get("requests", [])}
    open_idx = {a["index"] for a in payload["assertions"]}
    groups = {}
    for i, a in enumerate(snap.values.get("assertions", [])):
        req = requests_by_id.get(a.request_id, {})
        group = groups.setdefault(a.request_id, {
            "request_id": a.request_id,
            "name": req.get("name", ""),
            "method": req.get("method", ""),
            "assertions": [],
        })
        group["assertions"].append({
            "index": i,
            "request_id": a.request_id,
            "description": a.description,
            "script": a.script,
            "source_rule": a.source_rule,
            "confidence": a.confidence,
            "origin": getattr(a, "origin", "drafted"),
            "saved": i not in open_idx,          # decided and written to Postman earlier in this run
            "status": a.status,
            "reviewer_comment": a.reviewer_comment,
        })

    open_ids = {str(i) for i in open_idx}
    draft = {k: v for k, v in db.get_draft(thread_id).items() if k in open_ids}
    already_saved = sum(1 for a in snap.values.get("assertions", []) if a.status != "proposed")

    return {"run": run, "groups": list(groups.values()),
            "total": len(open_idx),
            "already_saved": already_saved,
            "draft": draft,
            "write_mode": os.getenv("WRITEBACK_MODE", "original").lower()}


class Decision(BaseModel):
    action: Literal["approve", "edit", "reject"]
    script: Optional[str] = None
    comment: Optional[str] = None


class ReviewSubmit(BaseModel):
    decisions: dict[str, Decision]   # key = assertion index as string


@app.put("/api/runs/{thread_id}/draft")
def save_progress(thread_id: str, body: ReviewSubmit):
    """Autosave: keep review decisions on the server so QA can leave and come back."""
    run = get_run_or_404(thread_id)
    if run["status"] != "pending_review":
        raise HTTPException(409, "This run is not waiting for review.")
    db.save_draft(thread_id, {k: v.model_dump(exclude_none=True) for k, v in body.decisions.items()})
    return {"saved": len(body.decisions)}


@app.post("/api/runs/{thread_id}/review")
def submit_review(thread_id: str, body: ReviewSubmit):
    run = get_run_or_404(thread_id)
    if run["status"] != "pending_review":
        raise HTTPException(409, "This run is not waiting for review.")

    for idx, d in body.decisions.items():
        if d.action != "approve" and not (d.comment or "").strip():
            raise HTTPException(422, f"Assertion #{idx} needs a reason for {d.action}.")
        if d.action == "edit" and not (d.script or "").strip():
            raise HTTPException(422, f"Assertion #{idx} is marked edit but has no script.")

    decisions = {k: v.model_dump(exclude_none=True) for k, v in body.decisions.items()}
    try:
        final = graph.invoke(Command(resume=decisions), cfg(thread_id))
    except Exception as e:
        db.update_run(thread_id, status="save_failed")
        raise HTTPException(502, f"Your review was recorded, but saving to Postman failed: {e}. "
                                 "Use Retry save once the problem is fixed.")
    return _complete(run, thread_id, final, submitted=set(body.decisions))


@app.post("/api/runs/{thread_id}/retry-save")
def retry_save(thread_id: str):
    """Re-run only the Postman write-back, using the review decisions already in the checkpoint."""
    run = get_run_or_404(thread_id)
    snap = graph.get_state(cfg(thread_id))
    if "writeback" not in (snap.next or ()):
        raise HTTPException(409, "This run has nothing waiting to be saved.")
    try:
        final = graph.invoke(None, cfg(thread_id))   # resumes from the failed node
    except Exception as e:
        db.update_run(thread_id, status="save_failed")
        raise HTTPException(502, f"Saving to Postman failed again: {e}")
    return _complete(run, thread_id, final)


def _complete(run, thread_id, final, submitted=None):
    counts = Counter(a.status for a in final["assertions"])
    summary = final.get("writeback_summary", {})
    copy_uid = final.get("working_copy_uid")
    if copy_uid:
        db.save_copy(run["collection_uid"], copy_uid)

    # Partial save: the graph looped back to review, so the run stays open for the rest
    still_open = "review" in (graph.get_state(cfg(thread_id)).next or ())
    status = "pending_review" if still_open else "completed"
    db.update_run(thread_id, status=status,
                  approved=counts.get("approved", 0),
                  edited=counts.get("edited", 0),
                  rejected=counts.get("rejected", 0),
                  written=summary.get("assertions_written", 0),
                  working_copy_uid=copy_uid)

    if not still_open:
        db.delete_draft(thread_id)
    elif submitted:
        db.save_draft(thread_id, {k: v for k, v in db.get_draft(thread_id).items() if k not in submitted})

    return {"status": status, "counts": counts, "writeback": summary,
            "remaining": counts.get("proposed", 0), "working_copy_uid": copy_uid}


# ------------------------------------------------------------------ run tests (Newman)
@app.get("/api/environments")
def list_environments():
    data = _cached("environments", lambda: _postman_get("/environments")["environments"])
    return [{"uid": e["uid"], "name": e["name"]} for e in data]


class StartTestRun(BaseModel):
    collection_uid: str
    workspace_id: Optional[str] = None
    environment_uid: Optional[str] = None


def _run_tests(run_id, collection_uid, environment_uid):
    try:
        res = newman_runner.run_collection(collection_uid, environment_uid)
        broken = any(e["request_error"] for e in res["executions"])
        db.update_test_run(run_id,
                           status="failed" if res["assertions_failed"] or broken else "passed",
                           requests=res["requests"],
                           assertions_total=res["assertions_total"],
                           assertions_failed=res["assertions_failed"],
                           duration_ms=res["duration_ms"],
                           results=json.dumps(res["executions"]))
    except Exception as e:
        print(f"[test run {run_id}] error: {e}")
        db.update_test_run(run_id, status="error", error=str(e))


@app.post("/api/test-runs", status_code=202)
def start_test_run(body: StartTestRun, background: BackgroundTasks):
    coll = next((c for c in fetch_collections(body.workspace_id) if c["uid"] == body.collection_uid), None)
    if not coll:
        raise HTTPException(404, "Collection not found in Postman")
    if db.latest_test_runs().get(coll["uid"], {}).get("status") == "running":
        raise HTTPException(409, "Tests are already running for this collection.")
    try:
        newman_runner.newman_path()
    except RuntimeError as e:
        raise HTTPException(400, str(e))

    env_name = None
    if body.environment_uid:
        env_name = next((e["name"] for e in list_environments() if e["uid"] == body.environment_uid), None)
    run_id = str(uuid.uuid4())
    db.create_test_run(run_id, coll["uid"], coll["name"], env_name)
    background.add_task(_run_tests, run_id, coll["uid"], body.environment_uid)
    return {"id": run_id, "status": "running"}


@app.get("/api/test-runs")
def list_test_runs(collection_uid: Optional[str] = None):
    return db.list_test_runs(collection_uid)


@app.get("/api/test-runs/{run_id}")
def get_test_run(run_id: str):
    run = db.get_test_run(run_id)
    if not run:
        raise HTTPException(404, "Test run not found")
    return run


# ------------------------------------------------------------------ step 6: confirm bugs in Jira
def _bug_cfg(run_id):
    return {"configurable": {"thread_id": f"bugs-{run_id}"}}


def _triage(run_id, inputs):
    try:
        bug_graph.invoke(inputs, _bug_cfg(run_id))
        db.update_test_run(run_id, triage_status="pending_confirm", triage_error=None)
    except Exception as e:
        print(f"[triage {run_id}] failed: {e}")
        db.update_test_run(run_id, triage_status="failed", triage_error=str(e))


@app.post("/api/test-runs/{run_id}/triage", status_code=202)
def start_triage(run_id: str, background: BackgroundTasks):
    run = db.get_test_run(run_id)
    if not run:
        raise HTTPException(404, "Test run not found")
    if run["status"] != "failed":
        raise HTTPException(409, "Only test runs with failures can be triaged.")
    if run.get("triage_status") in ("triaging", "pending_confirm", "done"):
        return {"status": run["triage_status"]}
    if not jira_client.configured():
        raise HTTPException(400, "Add JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN and JIRA_PROJECT_KEY to .env first.")

    rules = {}
    rules_path = rules_map().get(run["collection_name"])
    if rules_path:
        with open(rules_path, encoding="utf-8") as f:
            rules = yaml.safe_load(f) or {}
    db.update_test_run(run_id, triage_status="triaging", triage_error=None)
    background.add_task(_triage, run_id, {
        "test_run_id": run_id,
        "collection_name": run["collection_name"],
        "environment_name": run.get("environment_name") or "",
        "run_started_at": run["started_at"],
        "rules": rules,
        "results": run["results"],
    })
    return {"status": "triaging"}


def _story_keys(collection_name):
    """Request name -> jira_story from the collection's rules file."""
    path = rules_map().get(collection_name)
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return {name: (v or {}).get("jira_story") for name, v in (data.get("requests") or {}).items()}


def _auto_link(run_id, run):
    """Link any bug that isn't linked yet to its story from the rules file (e.g. after fixing the file)."""
    outcomes = run.get("bugs") or []
    pending = [o for o in outcomes if o.get("action") == "bug" and not o.get("linked")]
    if not pending or not jira_client.configured():
        return outcomes
    stories = _story_keys(run["collection_name"])
    changed = False
    for o in pending:
        story = o.get("story") or stories.get(o["request_name"])
        if story and jira_client.link_to_story(o["key"], story):
            o.update(story=story, linked=True)
            changed = True
    if changed:
        db.update_test_run(run_id, bugs=json.dumps(outcomes))
    return outcomes


@app.get("/api/test-runs/{run_id}/triage")
def get_triage(run_id: str):
    run = db.get_test_run(run_id)
    if not run:
        raise HTTPException(404, "Test run not found")
    snap = bug_graph.get_state(_bug_cfg(run_id))
    payload = next((t.interrupts[0].value for t in snap.tasks if t.interrupts), None)
    items = payload["items"] if payload else (snap.values or {}).get("items", [])
    summary = {k: run[k] for k in ("id", "collection_uid", "collection_name", "environment_name", "started_at",
                                    "assertions_total", "assertions_failed", "triage_status", "triage_error", "triaged_at")}
    outcomes = _auto_link(run_id, run)
    return {"run": summary, "items": items, "outcomes": outcomes,
            "jira_url": jira_client.base_url(),
            "can_retry": "jira" in (snap.next or ())}


class BugDecision(BaseModel):
    action: Literal["bug", "comment", "not_bug"]
    title: Optional[str] = None
    severity: Optional[Literal["critical", "major", "minor", "trivial"]] = None
    category: Optional[str] = None
    comment: Optional[str] = None
    story: Optional[str] = None      # Jira story to link; defaults to jira_story from the rules file


class BugConfirm(BaseModel):
    decisions: dict[str, BugDecision] = {}


@app.post("/api/test-runs/{run_id}/triage/confirm")
def confirm_bugs(run_id: str, body: BugConfirm):
    run = db.get_test_run(run_id)
    if not run:
        raise HTTPException(404, "Test run not found")
    snap = bug_graph.get_state(_bug_cfg(run_id))
    waiting = any(t.interrupts for t in snap.tasks)
    retrying = "jira" in (snap.next or ()) and not waiting
    if not waiting and not retrying:
        raise HTTPException(409, "This test run has nothing waiting for confirmation.")

    if waiting:
        for idx, d in body.decisions.items():
            if d.action == "bug" and not (d.title or "").strip():
                raise HTTPException(422, f"Failure #{idx} needs a bug title.")
            if d.action == "not_bug" and not (d.comment or "").strip():
                raise HTTPException(422, f"Failure #{idx} needs a reason for 'Not a bug'.")
    try:
        if waiting:
            final = bug_graph.invoke(Command(resume={k: v.model_dump(exclude_none=True)
                                                     for k, v in body.decisions.items()}), _bug_cfg(run_id))
        else:
            final = bug_graph.invoke(None, _bug_cfg(run_id))   # resume the Jira step after a failure
    except Exception as e:
        db.update_test_run(run_id, triage_status="pending_confirm", triage_error=str(e))
        raise HTTPException(502, f"Your decisions are recorded, but Jira failed: {e}. Use Retry to finish.")

    outcomes = final.get("outcomes", [])
    db.update_test_run(run_id, triage_status="done", triage_error=None, bugs=json.dumps(outcomes))
    return {"outcomes": outcomes, "jira_url": jira_client.base_url()}


class LinkStory(BaseModel):
    story: str


@app.post("/api/test-runs/{run_id}/bugs/{index}/link")
def link_bug_to_story(run_id: str, index: int, body: LinkStory):
    """Link an already-created bug to a story (e.g. when no story was known at creation)."""
    run = db.get_test_run(run_id)
    if not run:
        raise HTTPException(404, "Test run not found")
    bugs = run["bugs"]
    outcome = next((b for b in bugs if b["index"] == index and b["action"] == "bug"), None)
    if not outcome:
        raise HTTPException(404, "No bug was created for this failure")
    story = body.story.strip().upper()
    if not re.match(r"^[A-Z][A-Z0-9]+-\d+$", story):
        raise HTTPException(422, f'"{body.story}" doesn\'t look like a Jira key such as RB-1.')
    if not jira_client.link_to_story(outcome["key"], story):
        raise HTTPException(502, f"Jira couldn't link {outcome['key']} to {story}. Check that {story} exists.")
    outcome.update(story=story, linked=True)
    db.update_test_run(run_id, bugs=json.dumps(bugs))
    return outcome


# ------------------------------------------------------------------ metrics
@app.get("/api/metrics")
def metrics():
    done = [r for r in db.all_runs() if r["status"] == "completed"]
    reviewed = sum(r["approved"] + r["edited"] + r["rejected"] for r in done)
    overrides = sum(r["edited"] + r["rejected"] for r in done)
    return {
        "reviews_completed": len(done),
        "assertions_saved": sum(r["written"] for r in done),
        "override_rate": round(overrides / reviewed * 100, 1) if reviewed else None,
        "collections_covered": len({r["collection_uid"] for r in done}),
    }

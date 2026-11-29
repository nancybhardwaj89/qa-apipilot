"""Step 6: triage failed assertions, let QA confirm (Gate 2), then create linked bugs in Jira.

    triage  ->  confirm (interrupt: QA decides)  ->  jira (create / comment)  ->  END
"""
import os
import json
import sqlite3
import hashlib
from typing import Literal, TypedDict

import yaml
from pydantic import BaseModel
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt
from langgraph.checkpoint.sqlite import SqliteSaver

from integrations import jira_client as jc


class BugState(TypedDict):
    test_run_id: str
    collection_name: str
    environment_name: str
    run_started_at: str
    rules: dict
    results: list
    items: list           # triaged failures shown to QA
    decisions: dict       # QA's Gate 2 decisions
    outcomes: list        # what happened in Jira


class Triage(BaseModel):
    label: Literal["defect", "bad_assertion", "environment", "test_data", "inconclusive"]
    reason: str
    confidence: float
    bug_title: str
    severity: Literal["critical", "major", "minor", "trivial"]


PROMPT = """You are a senior API QA engineer triaging one failed API test assertion.

Classify the failure as exactly one of:
- defect: the API behaves differently from the rules below. A real bug to report.
- bad_assertion: the assertion itself is wrong, too strict, or checks something the rules don't require.
- environment: network errors, timeouts, auth or credential setup, service down, wrong base URL.
- test_data: caused by missing or stale data (deleted or reset records, wrong ids), not by the API logic.
- inconclusive: not enough evidence to decide.

Reading the error: Postman uses Chai, whose messages read "expected <ACTUAL> to equal <EXPECTED>".
So "expected 'red' to equal 'blue'" means the API returned 'red' and the test expected 'blue'.
Check which value the request sent before deciding who is wrong.

RULES FOR THIS REQUEST (source of truth):
{rules}

GLOBAL RULES:
{global_rules}

FAILURE:
Request: {method} {url}
Status: {status}
Response time: {rt} ms
Failed assertion: {assertion}
Error: {error}
Request body sent (truncated, secrets masked):
{req_body}
Response body (truncated, secrets masked):
{body}

Return:
- label
- reason: 1-2 sentences that cite the evidence above.
- confidence: 0.0-1.0.
- bug_title: always fill it. A concise Jira title like "<what is wrong>: expected <x>, got <y>".
- severity: critical (data loss, security, service down), major (core behaviour wrong), minor (non-core), trivial.

Return ONLY the JSON object matching the schema, no markdown or code fences."""

_triager = None


def triager():
    global _triager
    if _triager is None:
        llm = ChatGroq(model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"), temperature=0)
        _triager = llm.with_structured_output(Triage, method="json_schema").with_retry(stop_after_attempt=3)
    return _triager


def fingerprint(collection, request_name, assertion):
    raw = f"{collection}|{request_name}|{assertion}".lower()
    return hashlib.sha1(raw.encode()).hexdigest()[:10]


# ---------------------------------------------------------------- nodes
def triage_node(state):
    rules = state.get("rules") or {}
    req_rules = rules.get("requests") or {}
    items = []
    for ex in state["results"]:
        failed = [a for a in ex["assertions"] if not a["passed"]]
        if ex.get("request_error"):
            failed = [{"name": "Request completes", "error": ex["request_error"]}]
        rr = req_rules.get(ex["name"]) or {}
        for a in failed:
            if ex.get("request_error"):
                t = {"label": "environment", "confidence": 0.9, "severity": "major",
                     "reason": f"The request never got a response: {ex['request_error']}",
                     "bug_title": f"{ex['name']}: request fails ({ex['request_error'][:80]})"}
            else:
                try:
                    t = triager().invoke(PROMPT.format(
                        rules=yaml.dump({k: v for k, v in rr.items() if k != "jira_story"}) or "(none)",
                        global_rules=yaml.dump(rules.get("global") or {}) or "(none)",
                        method=ex.get("method"), url=ex.get("url"), status=ex.get("status_code"),
                        rt=ex.get("response_time"), assertion=a["name"], error=a.get("error"),
                        req_body=(ex.get("request_body") or "(none)")[:1500],
                        body=(ex.get("response_excerpt") or "")[:1500],
                    )).model_dump()
                except Exception as e:
                    t = {"label": "inconclusive", "confidence": 0.0, "severity": "minor",
                         "reason": f"Couldn't triage automatically ({str(e)[:120]}).",
                         "bug_title": f"{ex['name']}: {a['name']} fails"}
            fp = fingerprint(state["collection_name"], ex["name"], a["name"])
            items.append({
                "index": len(items),
                "request_name": ex["name"], "method": ex.get("method"), "url": ex.get("url"),
                "status_code": ex.get("status_code"), "response_time": ex.get("response_time"),
                "assertion": a["name"], "error": a.get("error"),
                "response_excerpt": ex.get("response_excerpt"),
                "request_body": ex.get("request_body"),
                "story": rr.get("jira_story"),
                "fingerprint": fp,
                "existing_bug": jc.find_open_bug(f"qap-{fp}"),
                **t,
            })
    return {"items": items, "outcomes": []}


def confirm_node(state):
    """Gate 2: nothing reaches Jira until QA has decided on every failure."""
    decisions = interrupt({"items": state["items"]})
    return {"decisions": decisions}


def _evidence(state, it):
    return [
        jc.heading("Steps to reproduce"),
        jc.ordered([f'Select the "{state.get("environment_name") or "default"}" environment.',
                 f'Send {it["method"]} {it["url"]} (request "{it["request_name"]}" in collection '
                 f'"{state["collection_name"]}").',
                 f'Check the assertion "{it["assertion"]}".']),
        jc.heading("Expected"),
        jc.para(it["assertion"]),
        jc.heading("Actual"),
        jc.bullets([f'Error: {it.get("error") or "-"}',
                 f'Status: {it.get("status_code") or "no response"}',
                 f'Response time: {it.get("response_time") if it.get("response_time") is not None else "-"} ms']),
        *([jc.heading("Request body (secrets masked)"), jc.code(it["request_body"])] if it.get("request_body") else []),
        jc.heading("Response body (truncated, secrets masked)"),
        jc.code(it.get("response_excerpt") or "(not captured)"),
    ]


def jira_node(state):
    outcomes = list(state.get("outcomes") or [])
    done = {o["index"] for o in outcomes}            # safe to re-run after a partial failure
    for it in state["items"]:
        if it["index"] in done:
            continue
        d = (state.get("decisions") or {}).get(str(it["index"])) or {}
        action = d.get("action")
        base = {"index": it["index"], "request_name": it["request_name"], "assertion": it["assertion"],
                "ai_label": it["label"], "ai_confidence": it["confidence"]}   # kept for evals

        if action == "bug":
            label = f"qap-{it['fingerprint']}"
            existing = jc.find_open_bug(label)       # created on an earlier attempt? reuse it
            if existing:
                key = existing["key"]
            else:
                body = jc.doc(
                    jc.para(f'Found by QA APIPilot in test run {state["test_run_id"]} '
                            f'({state.get("run_started_at", "")}), confirmed by QA.'),
                    *_evidence(state, it),
                    jc.heading("Triage"),
                    jc.para(f'AI category: {it["label"]} ({round(it["confidence"] * 100)}%). {it["reason"]}'),
                    *([jc.para(f'QA note: {d["comment"]}')] if d.get("comment") else []),
                )
                key = jc.create_bug(d.get("title") or it["bug_title"], body,
                                    ["qa-apipilot", label], d.get("severity") or it["severity"])
            story = (d.get("story") or it.get("story") or "").strip().upper() or None
            linked = jc.link_to_story(key, story) if story else False
            outcomes.append({**base, "action": "bug", "key": key, "url": jc.browse_url(key),
                             "story": story, "linked": linked})

        elif action == "comment" and it.get("existing_bug"):
            key = it["existing_bug"]["key"]
            jc.add_comment(key, jc.doc(
                jc.para(f'Seen again in QA APIPilot test run {state["test_run_id"]} '
                        f'({state.get("run_started_at", "")}).'),
                *_evidence(state, it),
                *([jc.para(f'QA note: {d["comment"]}')] if d.get("comment") else []),
            ))
            outcomes.append({**base, "action": "comment", "key": key, "url": jc.browse_url(key)})

        else:
            outcomes.append({**base, "action": "not_bug", "category": d.get("category"),
                             "comment": d.get("comment")})
    return {"outcomes": outcomes}


def build_bug_graph(db_path="apipilot.db"):
    g = StateGraph(BugState)
    g.add_node("triage", triage_node)
    g.add_node("confirm", confirm_node)
    g.add_node("jira", jira_node)
    g.add_edge(START, "triage")
    g.add_edge("triage", "confirm")
    g.add_edge("confirm", "jira")
    g.add_edge("jira", END)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    return g.compile(checkpointer=SqliteSaver(conn))

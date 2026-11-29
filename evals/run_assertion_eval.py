"""Evaluate assertion drafting (step 2) on your real collection and rules file.

Scores, per request:
  rule_coverage   share of rules in the rules file that some assertion checks
  grounded        share of assertions that cite a real rule (no invented rules)
  valid_js        share of scripts that are valid JavaScript (needs Node on PATH)
  style           share of scripts following the house style (no conditionals, regex Content-Type, ...)
  judge           optional LLM-as-judge: share of assertions that correctly test their rule (--judge)

    python evals/run_assertion_eval.py                 # dataset from COLLECTION_UID + rules, then evaluate
    python evals/run_assertion_eval.py --judge
"""
import os
import json
import shutil
import argparse
import tempfile
import subprocess

import yaml
import requests

from common import client, upsert_dataset, overlap
from langsmith import evaluate

from graph.parse_node import parse_node
from graph.generate_node import generate_node

DATASET = "qa-apipilot-assertions"


# ---------------------------------------------------------------- dataset
def expected_checks(rules, global_rules):
    checks = []
    if "expect_status" in rules:
        checks.append({"id": "status", "rule": "expect_status"})
    if global_rules.get("max_response_time_ms"):
        checks.append({"id": "response_time", "rule": "max_response_time_ms"})
    if global_rules.get("content_type"):
        checks.append({"id": "content_type", "rule": "content_type"})
    if rules.get("response_type"):
        checks.append({"id": "response_type", "rule": "response_type"})
    for field in (rules.get("response_fields") or {}):
        checks.append({"id": f"field:{field}", "rule": f"response_fields {field}"})
    for text in rules.get("rules", []) or []:
        checks.append({"id": f"rule:{text}", "rule": str(text)})
    return checks


def build_examples(rules_path):
    with open(rules_path, encoding="utf-8") as f:
        rules = yaml.safe_load(f)
    r = requests.get(f'https://api.getpostman.com/collections/{os.getenv("COLLECTION_UID")}',
                     headers={"X-Api-Key": os.getenv("POSTMAN_API_KEY")}, timeout=30)
    r.raise_for_status()
    parsed = parse_node({"collection": r.json()["collection"]})["requests"]
    examples = []
    for req in parsed:
        req_rules = (rules.get("requests") or {}).get(req["name"])
        if not req_rules:
            continue
        req = {**req, "existing_tests": []}          # judge the drafting, not what's already saved
        clean_rules = {k: v for k, v in req_rules.items() if k != "jira_story"}
        examples.append({
            "inputs": {"request": req, "rules": clean_rules, "global_rules": rules.get("global") or {}},
            "outputs": {"checks": expected_checks(clean_rules, rules.get("global") or {})},
        })
    return examples


# ---------------------------------------------------------------- target
def target(inputs):
    state = {"requests": [inputs["request"]],
             "rules": {"global": inputs["global_rules"], "requests": {inputs["request"]["name"]: inputs["rules"]}}}
    out = generate_node(state)["assertions"]
    return {"assertions": [{"description": a.description, "script": a.script, "source_rule": a.source_rule,
                            "confidence": a.confidence} for a in out]}


# ---------------------------------------------------------------- evaluators
def _covers(check, assertions):
    scripts = " ".join(a["script"] for a in assertions)
    cid = check["id"]
    if cid == "status":
        return ".to.have.status(" in scripts
    if cid == "response_time":
        return "responseTime" in scripts
    if cid == "content_type":
        return "Content-Type" in scripts or "content-type" in scripts.lower()
    if cid == "response_type":
        return "isArray" in scripts or "'array'" in scripts or '"array"' in scripts
    if cid.startswith("field:"):
        return cid.split(":", 1)[1] in scripts
    return any(overlap(check["rule"], a["source_rule"]) >= 0.6 for a in assertions)


def rule_coverage(outputs, reference_outputs):
    checks = reference_outputs["checks"]
    covered = [c["id"] for c in checks if _covers(c, outputs["assertions"])]
    return {"key": "rule_coverage", "score": len(covered) / len(checks) if checks else 1.0,
            "comment": "missing: " + ", ".join(c["id"] for c in checks if c["id"] not in covered)}


def grounded(outputs, reference_outputs):
    known = [c["rule"] for c in reference_outputs["checks"]] + [c["id"] for c in reference_outputs["checks"]]
    a = outputs["assertions"]
    ok = [x for x in a if any(overlap(k, x["source_rule"]) >= 0.5 or k.lower() in x["source_rule"].lower() for k in known)]
    return {"key": "grounded", "score": len(ok) / len(a) if a else 0.0}


def valid_js(outputs):
    node = shutil.which("node")
    scripts = [a["script"] for a in outputs["assertions"]]
    if not node or not scripts:
        return {"key": "valid_js", "score": None, "comment": "node not found" if not node else "no scripts"}
    good = 0
    with tempfile.TemporaryDirectory() as tmp:
        for i, s in enumerate(scripts):
            path = os.path.join(tmp, f"a{i}.js")
            with open(path, "w", encoding="utf-8") as f:
                f.write(s)
            good += subprocess.run([node, "--check", path], capture_output=True).returncode == 0
    return {"key": "valid_js", "score": good / len(scripts)}


def style(outputs):
    scripts = [a["script"] for a in outputs["assertions"]]
    if not scripts:
        return {"key": "style", "score": 0.0}

    def ok(s):
        if "\\n" in s or "if (" in s or "if(" in s:
            return False
        if "Content-Type" in s and ".to.match(" not in s and ".to.include(" not in s:
            return False
        if "responseTime" in s and "pm.expect(pm.response.responseTime)" not in s:
            return False
        return s.strip().startswith("pm.test(")
    return {"key": "style", "score": sum(ok(s) for s in scripts) / len(scripts)}


JUDGE_PROMPT = """You review Postman test assertions. For each assertion, answer whether the script
correctly and reliably checks its cited rule against a correct API (no false failures, no checks
that can never fail). Rules: {rules}
Assertions (JSON): {assertions}
Return JSON: {{"verdicts": [true|false, ...]}} in the same order, nothing else."""


def make_judge():
    from langchain_groq import ChatGroq
    llm = ChatGroq(model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"), temperature=0)

    def judge(inputs, outputs):
        a = outputs["assertions"]
        if not a:
            return {"key": "judge", "score": 0.0}
        raw = llm.invoke(JUDGE_PROMPT.format(rules=json.dumps({**inputs["rules"], "global": inputs["global_rules"]}),
                                             assertions=json.dumps([{"rule": x["source_rule"], "script": x["script"]} for x in a])))
        text = raw.content.strip().strip("`").removeprefix("json").strip()
        try:
            verdicts = json.loads(text)["verdicts"]
        except (ValueError, KeyError):
            return {"key": "judge", "score": None, "comment": "judge returned unreadable output"}
        return {"key": "judge", "score": sum(bool(v) for v in verdicts) / len(verdicts)}
    return judge


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", default="rules/restful_booker_rules.yaml")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--dataset-only", action="store_true")
    args = ap.parse_args()

    c = client()
    upsert_dataset(c, DATASET, "Requests + rules; reference = checks every rule implies.", build_examples(args.rules))
    if not args.dataset_only:
        evaluators = [rule_coverage, grounded, valid_js, style] + ([make_judge()] if args.judge else [])
        model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").split("/")[-1]
        evaluate(target, data=DATASET, evaluators=evaluators,
                 experiment_prefix=f"assertions-{model}", max_concurrency=1, client=c)

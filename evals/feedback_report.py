"""Human-in-the-loop metrics from your real reviews, plus an optional export of QA-confirmed
triage decisions into the LangSmith triage dataset (validated feedback only, never raw guesses).

    python evals/feedback_report.py
    python evals/feedback_report.py --export      # add confirmed Gate 2 decisions to the triage dataset
"""
import json
import argparse
import sqlite3

import yaml

from common import client, upsert_dataset

LABEL_FROM_QA = {"bug": "defect", "comment": "defect"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--export", action="store_true")
    args = ap.parse_args()

    con = sqlite3.connect("apipilot.db")
    con.row_factory = sqlite3.Row

    # ---- Gate 1: how often QA corrects drafted assertions
    rows = con.execute("SELECT approved, edited, rejected FROM runs WHERE status='completed' AND COALESCE(mode,'draft')='draft'").fetchall()
    reviewed = sum(r["approved"] + r["edited"] + r["rejected"] for r in rows)
    overrides = sum(r["edited"] + r["rejected"] for r in rows)
    print("Gate 1, assertion review")
    print(f"  drafts reviewed: {reviewed}  edited: {sum(r['edited'] for r in rows)}  rejected: {sum(r['rejected'] for r in rows)}")
    print(f"  human override rate: {overrides / reviewed:.0%}" if reviewed else "  no completed drafts yet")

    # ---- Gate 2: how often QA agrees with the triage suggestion
    runs = con.execute("SELECT * FROM test_runs WHERE triage_status='done'").fetchall()
    agree = total = false_bug = suggested_bug = 0
    examples = []
    for run in runs:
        results = {(e["name"], a["name"]): e for e in json.loads(run["results"] or "[]") for a in e["assertions"]}
        rules = {}
        try:
            for path in __import__("glob").glob("rules/*.yaml"):
                d = yaml.safe_load(open(path, encoding="utf-8")) or {}
                if d.get("collection") == run["collection_name"]:
                    rules = d
        except yaml.YAMLError:
            pass
        for o in json.loads(run["bugs"] or "[]"):
            truth = LABEL_FROM_QA.get(o["action"]) or {"other": "inconclusive"}.get(o.get("category"), o.get("category"))
            ai = o.get("ai_label")
            if ai:
                total += 1
                agree += ai == truth
                suggested_bug += ai == "defect"
                false_bug += ai == "defect" and truth != "defect"
            ex = results.get((o["request_name"], o["assertion"]))
            if ex and truth:
                one = {**ex, "assertions": [a for a in ex["assertions"] if a["name"] == o["assertion"]]}
                req_rules = {k: v for k, v in ((rules.get("requests") or {}).get(o["request_name"]) or {}).items() if k != "jira_story"}
                examples.append({"inputs": {"execution": one, "rules": {"global": rules.get("global") or {},
                                                                         "requests": {o["request_name"]: req_rules}}},
                                 "outputs": {"labels": [truth], "why": f"QA decision: {o.get('comment') or o['action']}"}})
    print("Gate 2, bug triage")
    if total:
        print(f"  failures triaged: {total}  QA agreed with the agent: {agree / total:.0%}")
        print(f"  suggested bugs QA rejected (false bug rate): {false_bug / suggested_bug:.0%}" if suggested_bug else "  no bugs suggested")
    else:
        print("  no confirmed triage with agent labels yet (runs before this update didn't record them)")

    if args.export:
        if not examples:
            print("Nothing to export yet.")
            return
        upsert_dataset(client(), "qa-apipilot-triage", "Failed assertions with the correct triage category.", examples)


if __name__ == "__main__":
    main()

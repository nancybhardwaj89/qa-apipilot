"""Evaluate the triage step (step 6) against hand-labelled failures.

    python evals/run_triage_eval.py            # upload/refresh dataset and run an experiment
    python evals/run_triage_eval.py --dataset-only
"""
import os
import argparse

from common import client, upsert_dataset
from langsmith import evaluate

from triage_seed import CASES
from graph import bug_graph
from integrations import jira_client

DATASET = "qa-apipilot-triage"
jira_client.find_open_bug = lambda label: None      # evals never call Jira


def target(inputs):
    state = {"collection_name": "eval", "rules": inputs["rules"], "results": [inputs["execution"]]}
    item = bug_graph.triage_node(state)["items"][0]
    return {"label": item["label"], "confidence": item["confidence"], "reason": item["reason"],
            "severity": item["severity"]}


def label_correct(outputs, reference_outputs):
    return {"key": "label_correct", "score": int(outputs["label"] in reference_outputs["labels"])}


def summary(outputs, reference_outputs):
    pairs = list(zip([o["label"] for o in outputs], [r["labels"] for r in reference_outputs]))
    predicted_defect = [ok for p, ok in pairs if p == "defect"]
    true_defect = [p for p, ok in pairs if ok == ["defect"]]
    false_bugs = sum(1 for p, ok in pairs if p == "defect" and "defect" not in ok)
    results = [
        {"key": "accuracy", "score": sum(p in ok for p, ok in pairs) / len(pairs)},
        {"key": "false_bug_rate", "score": false_bugs / len(predicted_defect) if predicted_defect else 0.0},
    ]
    if true_defect:
        results.append({"key": "defect_recall", "score": sum(p == "defect" for p in true_defect) / len(true_defect)})
    return {"results": results}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset-only", action="store_true")
    ap.add_argument("--reset-dataset", action="store_true",
                    help="delete and re-create the dataset after changing triage_seed.py")
    ap.add_argument("--repetitions", type=int, default=3,
                    help="run every example this many times; LLM answers vary, so average several runs")
    args = ap.parse_args()
    c = client()
    if args.reset_dataset and c.has_dataset(dataset_name=DATASET):
        c.delete_dataset(dataset_name=DATASET)
        print(f'Deleted dataset "{DATASET}" (its old experiments go with it).')
    upsert_dataset(c, DATASET, "Failed assertions with the correct triage category.", CASES)
    if not args.dataset_only:
        model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").split("/")[-1]
        evaluate(target, data=DATASET, evaluators=[label_correct], summary_evaluators=[summary],
                 experiment_prefix=f"triage-{model}", num_repetitions=args.repetitions,
                 max_concurrency=1, client=c)

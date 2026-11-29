"""Update dataset examples in place after editing triage_seed.py, keeping existing experiments.

Examples are matched by their reference "why" text, so edit inputs or labels freely, but keep each
case's "why" the same (or this script will treat it as a new case).

    python evals/sync_dataset.py
"""
from common import client
from triage_seed import CASES

DATASET = "qa-apipilot-triage"


def main():
    c = client()
    ds = c.read_dataset(dataset_name=DATASET)
    by_why = {(e.outputs or {}).get("why"): e for e in c.list_examples(dataset_id=ds.id)}
    updated, added = 0, []
    for case in CASES:
        ex = by_why.get(case["outputs"]["why"])
        if ex is None:
            added.append(case)
        elif ex.inputs != case["inputs"] or ex.outputs != case["outputs"]:
            c.update_example(example_id=ex.id, inputs=case["inputs"], outputs=case["outputs"])
            updated += 1
    if added:
        c.create_examples(dataset_id=ds.id, examples=added)
    print(f'Dataset "{DATASET}": {updated} updated, {len(added)} added.')


if __name__ == "__main__":
    main()

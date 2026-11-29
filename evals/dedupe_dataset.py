"""Remove duplicate examples from a LangSmith dataset (keeps the oldest copy).

    python evals/dedupe_dataset.py qa-apipilot-triage
"""
import sys

from common import client, _key


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else "qa-apipilot-triage"
    c = client()
    ds = c.read_dataset(dataset_name=name)
    examples = sorted(c.list_examples(dataset_id=ds.id), key=lambda e: e.created_at)
    seen, dupes = set(), []
    for e in examples:
        k = _key(e.inputs)
        if k in seen:
            dupes.append(e.id)
        else:
            seen.add(k)
    if dupes:
        c.delete_examples(example_ids=dupes)
    print(f'Dataset "{name}": removed {len(dupes)} duplicates, {len(seen)} examples left.')


if __name__ == "__main__":
    main()

"""Shared helpers for QA APIPilot evals."""
import os
import re
import sys
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from langsmith import Client  # noqa: E402

WORD = re.compile(r"[a-z0-9]+")


def tokens(text):
    return set(WORD.findall(str(text).lower()))


def overlap(a, b):
    """Share of a's words that also appear in b (0..1)."""
    ta, tb = tokens(a), tokens(b)
    return len(ta & tb) / len(ta) if ta else 0.0


def client():
    if not os.getenv("LANGSMITH_API_KEY"):
        sys.exit("Add LANGSMITH_API_KEY to .env (smith.langchain.com > Settings > API Keys).")
    return Client()


def _key(inputs):
    """Stable fingerprint of an example's inputs, independent of key order after a round trip."""
    return json.dumps(inputs, sort_keys=True, default=str)


def upsert_dataset(c, name, description, examples):
    """Create the dataset if needed and add examples whose inputs aren't there yet."""
    if c.has_dataset(dataset_name=name):
        ds = c.read_dataset(dataset_name=name)
        existing = {_key(e.inputs) for e in c.list_examples(dataset_id=ds.id)}
    else:
        ds = c.create_dataset(dataset_name=name, description=description)
        existing = set()
    new = [e for e in examples if _key(e["inputs"]) not in existing]
    if new:
        c.create_examples(dataset_id=ds.id, examples=new)
    print(f'Dataset "{name}": {len(new)} added, {len(existing) + len(new)} total.')
    return ds

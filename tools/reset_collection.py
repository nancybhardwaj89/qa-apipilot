"""Remove every QA APIPilot assertion block from a Postman collection.

Everything else in the collection (requests, bodies, auth, your own scripts such as
pm.environment.set) is left exactly as it is. A backup is saved to backups/ first.

Usage (from the project root, venv active):
    python tools/reset_collection.py              # uses COLLECTION_UID from .env
    python tools/reset_collection.py <collection-uid>
"""
import os
import sys
import json
import datetime
import pathlib

import requests
from dotenv import load_dotenv

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
load_dotenv()

from graph.writeback_node import API, START, _headers, _walk, _get_collection, _strip_previous  # noqa: E402


def main():
    uid = sys.argv[1] if len(sys.argv) > 1 else os.getenv("COLLECTION_UID")
    if not uid:
        sys.exit("Pass a collection UID or set COLLECTION_UID in .env")

    collection = _get_collection(uid)
    name = collection["info"]["name"]

    pathlib.Path("backups").mkdir(exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = f"backups/{stamp}_{uid}_before-reset.json"
    with open(backup, "w", encoding="utf-8") as f:
        json.dump(collection, f, indent=2)

    cleaned = 0
    for item in _walk(collection["item"]):
        for event in item.get("event", []):
            if event.get("listen") != "test":
                continue
            lines = event["script"].get("exec", [])
            if isinstance(lines, str):
                lines = lines.splitlines()
            original = list(lines)
            while START in lines:          # older runs may have left more than one block
                lines = _strip_previous(lines)
            if lines != original:
                cleaned += 1
                print(f"  cleaned: {item['name']}")
            event["script"]["exec"] = lines

    if not cleaned:
        print(f'"{name}" has no QA APIPilot assertions. Nothing to do.')
        return

    resp = requests.put(f"{API}/collections/{uid}", headers=_headers(),
                        json={"collection": collection}, timeout=30)
    resp.raise_for_status()
    print(f'Done: removed QA APIPilot assertions from {cleaned} requests in "{name}".')
    print(f"Backup saved to {backup}")


if __name__ == "__main__":
    main()

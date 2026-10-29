"""Reset QA APIPilot for a clean end-to-end run.

1. Postman: removes every QA APIPilot assertion block from the collection (your own scripts stay).
2. Jira:    deletes bugs created by QA APIPilot (type Bug + label qa-apipilot). Stories are kept.
3. App:     deletes apipilot.db (reviews, test runs, progress, checkpoints).

Stop uvicorn first (Ctrl+C), otherwise the database file is locked.

Usage (project root, venv active):
    python tools/reset_all.py               # asks before each part
    python tools/reset_all.py --yes         # no questions
    python tools/reset_all.py --keep-jira   # leave Jira bugs alone
"""
import os
import sys
import json
import pathlib
import argparse
import datetime

import requests
from dotenv import load_dotenv

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
load_dotenv()

from graph.writeback_node import API, START, _headers, _walk, _get_collection, _strip_previous  # noqa: E402
from integrations import jira_client as jc  # noqa: E402


def ask(question, yes):
    if yes:
        return True
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def reset_postman(uid):
    collection = _get_collection(uid)
    pathlib.Path("backups").mkdir(exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    with open(f"backups/{stamp}_{uid}_before-reset.json", "w", encoding="utf-8") as f:
        json.dump(collection, f, indent=2)

    cleaned = 0
    for item in _walk(collection["item"]):
        for event in item.get("event", []):
            if event.get("listen") != "test":
                continue
            lines = event["script"].get("exec", [])
            if isinstance(lines, str):
                lines = lines.splitlines()
            before = list(lines)
            while START in lines:
                lines = _strip_previous(lines)
            if lines != before:
                cleaned += 1
            event["script"]["exec"] = lines
    if cleaned:
        r = requests.put(f"{API}/collections/{uid}", headers=_headers(), json={"collection": collection}, timeout=30)
        r.raise_for_status()
    print(f"  Postman: cleaned {cleaned} requests in \"{collection['info']['name']}\" (backup saved).")


def reset_jira(yes):
    if not jc.configured():
        print("  Jira: not configured in .env, skipped.")
        return
    jql = f'project = "{os.getenv("JIRA_PROJECT_KEY")}" AND issuetype = Bug AND labels = "qa-apipilot"'
    res = jc._req("GET", "/rest/api/3/search/jql", params={"jql": jql, "fields": "summary", "maxResults": 100})
    bugs = [(i["key"], i["fields"]["summary"]) for i in res.get("issues", [])]
    if not bugs:
        print("  Jira: no QA APIPilot bugs found.")
        return
    for key, summary in bugs:
        print(f"    {key}  {summary}")
    if not ask(f"  Delete these {len(bugs)} bugs? Stories are not touched.", yes):
        print("  Jira: kept.")
        return
    for key, _ in bugs:
        jc._req("DELETE", f"/rest/api/3/issue/{key}")
    print(f"  Jira: deleted {len(bugs)} bugs.")


def reset_db():
    removed = 0
    for name in ("apipilot.db", "apipilot.db-wal", "apipilot.db-shm"):
        if os.path.exists(name):
            try:
                os.remove(name)
                removed += 1
            except PermissionError:
                sys.exit("  App: apipilot.db is in use. Stop uvicorn (Ctrl+C) and run this again.")
    print("  App: history cleared." if removed else "  App: nothing to clear.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--keep-jira", action="store_true")
    args = ap.parse_args()

    uid = os.getenv("COLLECTION_UID")
    print("Resetting QA APIPilot")
    if uid and ask("1. Remove QA APIPilot assertions from the Postman collection?", args.yes):
        reset_postman(uid)
    if not args.keep_jira:
        print("2. Jira bugs created by QA APIPilot:")
        reset_jira(args.yes)
    if ask("3. Clear the app's reviews, test runs and history?", args.yes):
        reset_db()
    print("Done. Start uvicorn again and refresh the browser for a fresh run.")


if __name__ == "__main__":
    main()
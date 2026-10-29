import os
import copy
import json
import datetime
import pathlib
import requests

API = "https://api.getpostman.com"
START = "// --- QA APIPilot: approved assertions ---"
END = "// --- end QA APIPilot ---"


def _headers():
    return {"X-Api-Key": os.getenv("POSTMAN_API_KEY"), "Content-Type": "application/json"}


def _walk(items):
    for item in items:
        if "item" in item:          # folder
            yield from _walk(item["item"])
        else:
            yield item


def _strip_previous(lines):
    """Remove an earlier QA APIPilot block, so a re-run replaces it instead of duplicating it."""
    if START not in lines:
        return lines
    i = lines.index(START)
    j = lines.index(END, i) + 1 if END in lines[i:] else len(lines)
    before = lines[:i]
    while before and before[-1] == "":
        before.pop()
    return before + lines[j:]


def _get_collection(uid):
    r = requests.get(f"{API}/collections/{uid}", headers=_headers(), timeout=30)
    r.raise_for_status()
    return r.json()["collection"]


def writeback_node(state):
    """Write approved/edited assertions into Postman.

    WRITEBACK_MODE=original (default): updates the same collection in the same workspace.
    WRITEBACK_MODE=copy: writes to a separate "<name> [QA APIPilot]" working copy instead.

    Safeguards in both modes:
    - Starts from the LATEST version of the collection, so edits made in Postman since
      drafting are kept.
    - Saves a JSON backup to backups/ before writing.
    - Keeps existing scripts (e.g. pm.environment.set) and replaces only the QA APIPilot
      block between its start/end markers, so re-runs never duplicate assertions.
    """
    mode = os.getenv("WRITEBACK_MODE", "original").lower()
    uid = state["collection_uid"]

    # Requests QA made decisions on. Anything not reviewed in this run is left exactly as it is
    # in Postman, so a partial save never deletes assertions saved earlier.
    reviewed_ids = {a.request_id for a in state["assertions"] if a.status != "proposed"}

    by_request = {}
    for a in state["assertions"]:
        if a.status in ("approved", "edited"):
            by_request.setdefault(a.request_id, []).append((a.script, a.source_rule))

    latest = _get_collection(uid)

    pathlib.Path("backups").mkdir(exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = f"backups/{stamp}_{uid}.json"
    with open(backup, "w", encoding="utf-8") as f:
        json.dump(latest, f, indent=2)

    collection = copy.deepcopy(latest)
    updated_requests, written = 0, 0
    for item in _walk(collection["item"]):
        if item["id"] not in reviewed_ids:
            continue
        scripts = by_request.get(item["id"])
        events = item.setdefault("event", [])
        test_event = next((e for e in events if e.get("listen") == "test"), None)
        if test_event is None and not scripts:
            continue
        if test_event is None:
            test_event = {"listen": "test", "script": {"type": "text/javascript", "exec": []}}
            events.append(test_event)

        exec_lines = test_event["script"].get("exec", [])
        if isinstance(exec_lines, str):
            exec_lines = exec_lines.splitlines()
        exec_lines = _strip_previous(exec_lines)

        if scripts:
            block = ["", START]
            for script, rule in scripts:
                block.append("// rule: " + " ".join(str(rule).split()))
                block += script.splitlines()
            block.append(END)
            exec_lines = exec_lines + block
            updated_requests += 1
            written += len(scripts)

        test_event["script"]["exec"] = exec_lines

    summary = {"requests_updated": updated_requests, "assertions_written": written,
               "backup": backup, "mode": mode}

    if mode == "copy":
        info = collection["info"]
        info.pop("_postman_id", None)
        info.pop("uid", None)
        info["name"] = f"{info['name']} [QA APIPilot]"
        copy_uid = state.get("working_copy_uid")
        if copy_uid:
            resp = requests.put(f"{API}/collections/{copy_uid}", headers=_headers(),
                                json={"collection": collection}, timeout=30)
        else:
            workspace = state.get("workspace_id")
            url = f"{API}/collections?workspace={workspace}" if workspace else f"{API}/collections"
            resp = requests.post(url, headers=_headers(), json={"collection": collection}, timeout=30)
        resp.raise_for_status()
        summary["target"] = info["name"]
        return {"working_copy_uid": resp.json()["collection"]["uid"], "writeback_summary": summary}

    # Default: update the original collection in place (same workspace, same requests)
    resp = requests.put(f"{API}/collections/{uid}", headers=_headers(),
                        json={"collection": collection}, timeout=30)
    resp.raise_for_status()
    summary["target"] = collection["info"]["name"]
    return {"working_copy_uid": "", "writeback_summary": summary}

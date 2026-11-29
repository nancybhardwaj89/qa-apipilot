"""Run a Postman collection with Newman and turn the report into a compact, secret-free summary.

The collection and environment are fetched through the Postman API and written to a temporary
folder that is deleted after the run, so the API key never appears on a command line and
environment secrets never stay on disk. Only the parsed summary (no environment values) is kept.
"""
import os
import json
import shutil
import tempfile
import subprocess

import requests

from graph.parse_node import _redact

API = "https://api.getpostman.com"
EXCERPT_CHARS = 2000


def _get(path):
    r = requests.get(f"{API}{path}", headers={"X-Api-Key": os.getenv("POSTMAN_API_KEY")}, timeout=30)
    r.raise_for_status()
    return r.json()


def newman_path():
    exe = shutil.which("newman") or shutil.which("newman.cmd")
    if not exe:
        raise RuntimeError("Newman isn't installed. Run `npm install -g newman`, then restart the API.")
    return exe


def _url(url):
    if isinstance(url, str):
        return url
    if not isinstance(url, dict):
        return ""
    host = ".".join(url.get("host", []) or [])
    if url.get("port"):
        host += f':{url["port"]}'
    path = "/".join(url.get("path", []) or [])
    query = "&".join(f'{q.get("key")}={q.get("value")}' for q in url.get("query", []) or [] if not q.get("disabled"))
    out = f'{url.get("protocol", "https")}://{host}/{path}'
    return f"{out}?{query}" if query else out


def _excerpt(response):
    stream = (response or {}).get("stream")
    if not (isinstance(stream, dict) and stream.get("type") == "Buffer"):
        return ""
    text = bytes(stream.get("data", [])).decode("utf-8", "replace")
    try:
        text = json.dumps(_redact(json.loads(text)), indent=2)   # mask tokens/passwords in JSON bodies
    except (ValueError, TypeError):
        pass
    return text[:EXCERPT_CHARS]


def _request_body(req):
    """The raw request body, with passwords/tokens masked, so triage can compare request vs response."""
    raw = ((req or {}).get("body") or {}).get("raw") or ""
    if not raw:
        return ""
    try:
        raw = json.dumps(_redact(json.loads(raw)), indent=2)
    except (ValueError, TypeError):
        pass
    return raw[:EXCERPT_CHARS]


def parse_report(report):
    run = report.get("run", {})
    executions = []
    for ex in run.get("executions", []):
        item, req, resp = ex.get("item", {}), ex.get("request", {}), ex.get("response") or {}
        assertions = [
            {"name": a.get("assertion"), "passed": not a.get("error"),
             "error": (a.get("error") or {}).get("message")}
            for a in ex.get("assertions", []) or []
        ]
        request_error = (ex.get("requestError") or {}).get("message")
        failed = request_error or any(not a["passed"] for a in assertions)
        executions.append({
            "request_id": item.get("id"),
            "name": item.get("name"),
            "method": req.get("method"),
            "url": _url(req.get("url")),
            "status_code": resp.get("code"),
            "status_text": resp.get("status"),
            "response_time": resp.get("responseTime"),
            "assertions": assertions,
            "request_error": request_error,
            "response_excerpt": _excerpt(resp) if failed else None,
            "request_body": _request_body(req) if failed else None,
        })
    stats, timings = run.get("stats", {}), run.get("timings", {})
    return {
        "executions": executions,
        "requests": stats.get("requests", {}).get("total", len(executions)),
        "assertions_total": stats.get("assertions", {}).get("total", 0),
        "assertions_failed": stats.get("assertions", {}).get("failed", 0),
        "duration_ms": (timings.get("completed", 0) or 0) - (timings.get("started", 0) or 0),
    }


def run_collection(collection_uid, environment_uid=None):
    exe = newman_path()
    collection = _get(f"/collections/{collection_uid}")["collection"]
    environment = _get(f"/environments/{environment_uid}")["environment"] if environment_uid else None

    with tempfile.TemporaryDirectory(prefix="qa-apipilot-") as tmp:
        cpath, rpath = os.path.join(tmp, "collection.json"), os.path.join(tmp, "report.json")
        with open(cpath, "w", encoding="utf-8") as f:
            json.dump(collection, f)
        args = [exe, "run", cpath, "--reporters", "json", "--reporter-json-export", rpath,
                "--timeout-request", "30000", "--disable-unicode"]
        if environment:
            epath = os.path.join(tmp, "environment.json")
            with open(epath, "w", encoding="utf-8") as f:
                json.dump(environment, f)
            args += ["-e", epath]

        proc = subprocess.run(args, capture_output=True, text=True, timeout=600)
        if not os.path.exists(rpath):
            detail = (proc.stderr or proc.stdout or "").strip()[-600:]
            raise RuntimeError(f"Newman didn't produce a report. {detail}")
        with open(rpath, encoding="utf-8") as f:
            report = json.load(f)

    summary = parse_report(report)
    summary["environment_name"] = environment.get("name") if environment else None
    return summary

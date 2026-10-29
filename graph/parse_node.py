import json, re

SENSITIVE_KEYS = {"password", "token", "authorization", "cookie", "apikey", "api_key", "secret"}

def _redact(obj):
    if isinstance(obj, dict):
        return {k: ("***REDACTED***" if k.lower() in SENSITIVE_KEYS else _redact(v))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact(v) for v in obj]
    if isinstance(obj, str):
        return re.sub(r"token=[^;\s]+", "token=***REDACTED***", obj)
    return obj

def _walk(items):
    for item in items:
        if "item" in item:                 # folder: recurse
            yield from _walk(item["item"])
        else:
            yield item

def parse_node(state):
    parsed = []
    for item in _walk(state["collection"]["item"]):
        req = item["request"]
        url = req["url"]["raw"] if isinstance(req["url"], dict) else req["url"]
        headers = {h["key"]: h["value"] for h in req.get("header", [])}
        body = req.get("body", {}).get("raw", "")
        try:
            body = json.loads(body) if body else None
        except json.JSONDecodeError:
            pass                           # keep templated bodies as text
        existing_tests = [e["script"]["exec"] for e in item.get("event", [])
                          if e.get("listen") == "test"]
        parsed.append(_redact({
            "id": item["id"],
            "name": item["name"],
            "method": req["method"],
            "url": url,
            "headers": headers,
            "body": body,
            "auth_type": (req.get("auth") or {}).get("type"),
            "existing_tests": existing_tests,
        }))
    return {"requests": parsed}
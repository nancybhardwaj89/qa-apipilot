"""Small Jira Cloud client: find open bugs, create bugs, link them to stories, add comments."""
import os
import requests

PRIORITY = {"critical": "Highest", "major": "High", "minor": "Low", "trivial": "Lowest"}


def configured():
    return all(os.getenv(v) for v in ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_PROJECT_KEY"))


def base_url():
    return os.getenv("JIRA_BASE_URL", "").rstrip("/")


def browse_url(key):
    return f"{base_url()}/browse/{key}"


def _req(method, path, **kw):
    r = requests.request(method, f"{base_url()}{path}",
                         auth=(os.getenv("JIRA_EMAIL"), os.getenv("JIRA_API_TOKEN")),
                         headers={"Accept": "application/json"}, timeout=30, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"Jira {method} {path} failed ({r.status_code}): {r.text[:400]}")
    return r.json() if r.text else {}


# ---------------------------------------------------------------- Atlassian Document Format helpers
def text(t, marks=None):
    node = {"type": "text", "text": str(t)}
    if marks:
        node["marks"] = [{"type": m} for m in marks]
    return node


def para(*parts):
    return {"type": "paragraph", "content": [p if isinstance(p, dict) else text(p) for p in parts if p != ""]}


def heading(t, level=3):
    return {"type": "heading", "attrs": {"level": level}, "content": [text(t)]}


def ordered(items):
    return {"type": "orderedList", "content": [{"type": "listItem", "content": [para(i)]} for i in items]}


def bullets(items):
    return {"type": "bulletList", "content": [{"type": "listItem", "content": [para(i)]} for i in items]}


def code(t, language="json"):
    return {"type": "codeBlock", "attrs": {"language": language}, "content": [text(t or "(empty)")]}


def doc(*content):
    return {"type": "doc", "version": 1, "content": list(content)}


# ---------------------------------------------------------------- operations
def find_open_bug(label):
    """Open issue in the project carrying this fingerprint label, or None."""
    if not configured():
        return None
    jql = (f'project = "{os.getenv("JIRA_PROJECT_KEY")}" AND labels = "{label}" '
           f"AND statusCategory != Done ORDER BY created DESC")
    try:
        res = _req("GET", "/rest/api/3/search/jql",
                   params={"jql": jql, "fields": "summary,status", "maxResults": 1})
    except RuntimeError:
        return None
    issues = res.get("issues", [])
    if not issues:
        return None
    i = issues[0]
    return {"key": i["key"], "summary": i["fields"]["summary"],
            "status": i["fields"]["status"]["name"], "url": browse_url(i["key"])}


def create_bug(summary, description, labels, severity=None):
    fields = {
        "project": {"key": os.getenv("JIRA_PROJECT_KEY")},
        "summary": summary[:250],
        "issuetype": {"name": "Bug"},
        "description": description,
        "labels": labels,
    }
    if PRIORITY.get(severity):
        fields["priority"] = {"name": PRIORITY[severity]}
    try:
        return _req("POST", "/rest/api/3/issue", json={"fields": fields})["key"]
    except RuntimeError as e:
        if "priority" not in str(e).lower():
            raise
        fields.pop("priority")          # some project setups don't allow setting priority
        return _req("POST", "/rest/api/3/issue", json={"fields": fields})["key"]


def link_to_story(bug_key, story_key):
    """'Relates' link between the bug and its story. Returns False instead of failing the run."""
    try:
        _req("POST", "/rest/api/3/issueLink", json={
            "type": {"name": "Relates"},
            "inwardIssue": {"key": bug_key},
            "outwardIssue": {"key": story_key},
        })
        return True
    except RuntimeError as e:
        print(f"[jira] couldn't link {bug_key} to {story_key}: {e}")
        return False


def add_comment(key, body_doc):
    _req("POST", f"/rest/api/3/issue/{key}/comment", json={"body": body_doc})

import json
import sqlite3
import datetime

DB_PATH = "apipilot.db"


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def init():
    with _conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS runs (
            thread_id TEXT PRIMARY KEY,
            collection_uid TEXT,
            collection_name TEXT,
            status TEXT,
            started_at TEXT,
            updated_at TEXT,
            approved INTEGER DEFAULT 0,
            edited INTEGER DEFAULT 0,
            rejected INTEGER DEFAULT 0,
            written INTEGER DEFAULT 0,
            working_copy_uid TEXT)""")
        try:
            c.execute("ALTER TABLE runs ADD COLUMN mode TEXT DEFAULT 'draft'")
        except sqlite3.OperationalError:
            pass   # column already exists
        c.execute("""CREATE TABLE IF NOT EXISTS test_runs (
            id TEXT PRIMARY KEY,
            collection_uid TEXT,
            collection_name TEXT,
            environment_name TEXT,
            status TEXT,
            started_at TEXT,
            finished_at TEXT,
            requests INTEGER DEFAULT 0,
            assertions_total INTEGER DEFAULT 0,
            assertions_failed INTEGER DEFAULT 0,
            duration_ms INTEGER DEFAULT 0,
            results TEXT,
            error TEXT)""")
        for col in ("triage_status TEXT", "triage_error TEXT", "bugs TEXT", "triaged_at TEXT"):
            try:
                c.execute(f"ALTER TABLE test_runs ADD COLUMN {col}")
            except sqlite3.OperationalError:
                pass   # already added
        c.execute("""CREATE TABLE IF NOT EXISTS review_drafts (
            thread_id TEXT PRIMARY KEY,
            decisions TEXT,
            updated_at TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS working_copies (
            collection_uid TEXT PRIMARY KEY,
            copy_uid TEXT)""")


def create_run(thread_id, collection_uid, collection_name, mode="draft"):
    with _conn() as c:
        c.execute(
            "INSERT INTO runs (thread_id, collection_uid, collection_name, status, started_at, updated_at, mode) "
            "VALUES (?, ?, ?, 'generating', ?, ?, ?)",
            (thread_id, collection_uid, collection_name, _now(), _now(), mode),
        )


def update_run(thread_id, **fields):
    fields["updated_at"] = _now()
    cols = ", ".join(f"{k} = ?" for k in fields)
    with _conn() as c:
        c.execute(f"UPDATE runs SET {cols} WHERE thread_id = ?", (*fields.values(), thread_id))


def all_runs():
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM runs ORDER BY started_at DESC")]


def runs_with_status(status):
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM runs WHERE status = ? ORDER BY started_at DESC", (status,))]


def latest_runs():
    """Latest run per collection, keyed by collection_uid."""
    latest = {}
    for r in reversed(all_runs()):   # oldest first, newest overwrites
        if r["status"] == "cancelled":
            continue                  # a discarded review leaves the collection as it was
        latest[r["collection_uid"]] = r
    return latest


def get_copy(collection_uid):
    with _conn() as c:
        row = c.execute("SELECT copy_uid FROM working_copies WHERE collection_uid = ?",
                        (collection_uid,)).fetchone()
        return row["copy_uid"] if row else None


def save_copy(collection_uid, copy_uid):
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO working_copies (collection_uid, copy_uid) VALUES (?, ?)",
                  (collection_uid, copy_uid))


# ---------------- review progress (decisions not yet saved to Postman)
def get_draft(thread_id):
    with _conn() as c:
        row = c.execute("SELECT decisions FROM review_drafts WHERE thread_id = ?", (thread_id,)).fetchone()
        return json.loads(row["decisions"]) if row else {}


def save_draft(thread_id, decisions):
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO review_drafts (thread_id, decisions, updated_at) VALUES (?, ?, ?)",
                  (thread_id, json.dumps(decisions), _now()))


def delete_draft(thread_id):
    with _conn() as c:
        c.execute("DELETE FROM review_drafts WHERE thread_id = ?", (thread_id,))


# ---------------- test runs (Newman)
def create_test_run(run_id, collection_uid, collection_name, environment_name):
    with _conn() as c:
        c.execute("INSERT INTO test_runs (id, collection_uid, collection_name, environment_name, status, started_at) "
                  "VALUES (?, ?, ?, ?, 'running', ?)",
                  (run_id, collection_uid, collection_name, environment_name, _now()))


def update_test_run(run_id, **fields):
    if fields.get("status") in ("passed", "failed", "error"):
        fields["finished_at"] = _now()
    if fields.get("triage_status") == "done":
        fields["triaged_at"] = _now()
    cols = ", ".join(f"{k} = ?" for k in fields)
    with _conn() as c:
        c.execute(f"UPDATE test_runs SET {cols} WHERE id = ?", (*fields.values(), run_id))


def get_test_run(run_id):
    with _conn() as c:
        row = c.execute("SELECT * FROM test_runs WHERE id = ?", (run_id,)).fetchone()
    if not row:
        return None
    run = dict(row)
    run["results"] = json.loads(run["results"]) if run["results"] else []
    run["bugs"] = json.loads(run["bugs"]) if run.get("bugs") else []
    return run


def list_test_runs(collection_uid=None):
    sql = ("SELECT id, collection_uid, collection_name, environment_name, status, started_at, finished_at, "
           "requests, assertions_total, assertions_failed, duration_ms, error, triage_status, bugs FROM test_runs")
    args = ()
    if collection_uid:
        sql += " WHERE collection_uid = ?"
        args = (collection_uid,)
    with _conn() as c:
        rows = [dict(r) for r in c.execute(sql + " ORDER BY started_at DESC", args)]
    for r in rows:
        r["bugs"] = json.loads(r["bugs"]) if r.get("bugs") else []
    return rows


def latest_test_runs():
    latest = {}
    for r in reversed(list_test_runs()):
        latest[r["collection_uid"]] = r
    return latest

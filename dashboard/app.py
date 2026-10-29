import os
import sys
import glob
import html
import uuid
from collections import Counter

# Run from the project root so graph/, rules/, backups/ and apipilot.db resolve
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))   # before importing the graph

import yaml
import pandas as pd
import requests
import streamlit as st
from langgraph.types import Command

from graph.build_graph import build_graph
from dashboard import db

st.set_page_config(page_title="QA APIPilot", page_icon="🧭", layout="wide")
db.init()

if os.getenv("COLLECTION_UID") and os.getenv("WORKING_COPY_UID") and not db.get_copy(os.getenv("COLLECTION_UID")):
    db.save_copy(os.getenv("COLLECTION_UID"), os.getenv("WORKING_COPY_UID"))

# ---------------------------------------------------------------- look & feel
STATUS = {
    None:             ("Not tested",              "#EEF1F4", "#4A5868"),
    "generating":     ("Drafting assertions",     "#FFF4DF", "#7A4F0A"),
    "pending_review": ("Waiting for your review", "#FFF4DF", "#7A4F0A"),
    "completed":      ("Assertions saved",        "#E6F2EC", "#1F5A40"),
    "failed":         ("Run failed",              "#FBE9E6", "#8C2F22"),
}
STAGE_BY_STATUS = {None: 0, "failed": 0, "generating": 1, "pending_review": 2, "completed": 4}
STEPS = ["Pick a collection", "Draft assertions", "Review", "Save to Postman copy",
         "Run tests", "Confirm bugs in Jira"]
METHOD_COLORS = {"GET": "#2E7D5B", "POST": "#C7841E", "PUT": "#1F4E79",
                 "PATCH": "#6B4FA0", "DELETE": "#B54A3C"}

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..800&display=swap');
html, body, .stApp, .stMarkdown, button, input, textarea, [data-testid="stMetricValue"] {
  font-family: 'Archivo', system-ui, -apple-system, 'Segoe UI', sans-serif;
}
.block-container { max-width: 1180px; padding-top: 2.2rem; }
.app-title { font-stretch: 125%; font-weight: 800; font-size: 2.5rem; line-height: 1.05;
             color: #17212B; margin: 0; letter-spacing: -0.01em; }
.app-sub { color: #5B6B7D; font-size: 1.02rem; margin: .35rem 0 .2rem; }
.app-summary { color: #17212B; font-size: .95rem; margin: 0 0 1.2rem; }
.pipeline { display: flex; border: 1px solid #D5DDE5; border-radius: 6px; overflow: hidden;
            background: #fff; margin: .4rem 0 1rem; }
.pipeline .step { flex: 1; padding: .55rem .75rem .65rem; border-right: 1px solid #D5DDE5;
                  font-size: .84rem; color: #6B7A8F; line-height: 1.25; }
.pipeline .step:last-child { border-right: none; }
.pipeline .num { display: block; font-stretch: 70%; font-weight: 800; font-size: 1.15rem; color: #A9B5C1; }
.pipeline .done { background: #EAF3EE; color: #1F5A40; }
.pipeline .done .num { color: #2E7D5B; }
.pipeline .active { background: #FFF4DF; color: #6A4408; box-shadow: inset 0 -3px 0 #E8A33D; }
.pipeline .active .num { color: #C7841E; }
.pill { display: inline-block; padding: .12rem .6rem; border-radius: 999px; font-size: .8rem; font-weight: 600; }
.method { display: inline-block; font-stretch: 75%; font-weight: 800; font-size: .95rem;
          margin-right: .45rem; }
.req-heading { font-size: 1.15rem; font-weight: 700; color: #17212B; margin: 1.4rem 0 .4rem; }
.rule { color: #5B6B7D; font-size: .88rem; }
@media (max-width: 760px) { .pipeline { flex-direction: column; }
  .pipeline .step { border-right: none; border-bottom: 1px solid #D5DDE5; } }
</style>
""", unsafe_allow_html=True)


def pill(text, bg, fg):
    return f'<span class="pill" style="background:{bg};color:{fg}">{html.escape(text)}</span>'


def pipeline(stage):
    cells = []
    for i, label in enumerate(STEPS):
        cls = "done" if i < stage else "active" if i == stage else ""
        cells.append(f'<div class="step {cls}"><span class="num">{i + 1}</span>{label}</div>')
    st.markdown(f'<div class="pipeline">{"".join(cells)}</div>', unsafe_allow_html=True)


def confidence_pill(c):
    if c >= 0.9:
        return pill(f"Confidence {c:.2f}", "#E6F2EC", "#1F5A40")
    if c >= 0.7:
        return pill(f"Confidence {c:.2f}", "#FFF4DF", "#7A4F0A")
    return pill(f"Confidence {c:.2f}", "#FBE9E6", "#8C2F22")


def flash(msg):
    st.session_state["flash"] = msg
    st.rerun()


# ---------------------------------------------------------------- data
@st.cache_resource
def get_graph():
    return build_graph()


@st.cache_data(ttl=300)
def fetch_collections():
    r = requests.get("https://api.getpostman.com/collections",
                     headers={"X-Api-Key": os.getenv("POSTMAN_API_KEY")}, timeout=30)
    r.raise_for_status()
    return [c for c in r.json()["collections"] if not c["name"].endswith("[QA APIPilot]")]


def load_rules_map():
    """Map collection name -> rules file, using the `collection:` key inside each rules YAML."""
    mapping = {}
    for path in glob.glob(os.path.join("rules", "*.yaml")):
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
        except yaml.YAMLError:
            continue
        if data.get("collection"):
            mapping[data["collection"]] = path
    return mapping


def cfg(thread_id):
    return {"configurable": {"thread_id": thread_id}}


def pending_payload(graph, thread_id):
    snap = graph.get_state(cfg(thread_id))
    for task in snap.tasks:
        if task.interrupts:
            return task.interrupts[0].value, snap.values
    return None, snap.values


graph = get_graph()
collections = fetch_collections()
latest = db.latest_runs()
rules_map = load_rules_map()

# ---------------------------------------------------------------- header
waiting = len(db.runs_with_status("pending_review"))
testable = sum(1 for c in collections if c["name"] in rules_map)
st.markdown('<h1 class="app-title">QA APIPilot</h1>', unsafe_allow_html=True)
st.markdown('<p class="app-sub">From Postman collection to Jira bug, with QA in control.</p>',
            unsafe_allow_html=True)
st.markdown(f'<p class="app-summary"><b>{len(collections)}</b> collections in Postman, '
            f'<b>{testable}</b> ready to test, <b>{waiting}</b> waiting for your review.</p>',
            unsafe_allow_html=True)

if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"))

tab_cols, tab_review, tab_history = st.tabs(
    ["Collections", f"Review ({waiting})" if waiting else "Review", "History"])

# ---------------------------------------------------------------- collections
with tab_cols:
    c_search, c_toggle = st.columns([4, 1])
    query = c_search.text_input("Search", placeholder="Search collections by name",
                                label_visibility="collapsed")
    only_ready = c_toggle.toggle("Ready to test only")

    rows = []
    for c in collections:
        if query and query.lower() not in c["name"].lower():
            continue
        if only_ready and c["name"] not in rules_map:
            continue
        status = latest.get(c["uid"], {}).get("status")
        rows.append({
            "Collection": c["name"],
            "Rules": "Ready" if c["name"] in rules_map else "Missing",
            "Status": STATUS.get(status, STATUS[None])[0],
            "Last updated in Postman": c["updatedAt"][:16].replace("T", " "),
            "uid": c["uid"],
        })

    if not rows:
        st.info("No collections match. Clear the search or turn off \"Ready to test only\".")
    else:
        df = pd.DataFrame(rows)
        status_colors = {label: (bg, fg) for label, bg, fg in STATUS.values()}

        def style_status(v):
            bg, fg = status_colors.get(v, ("#fff", "#17212B"))
            return f"background-color:{bg};color:{fg};font-weight:600"

        def style_rules(v):
            return "color:#2E7D5B;font-weight:600" if v == "Ready" else "color:#8C2F22"

        styled = df.style.map(style_status, subset=["Status"]).map(style_rules, subset=["Rules"])
        event = st.dataframe(styled, hide_index=True, use_container_width=True,
                             on_select="rerun", selection_mode="single-row",
                             column_config={"uid": None}, key="collections_table")

        selected = event.selection.rows
        if not selected:
            st.caption("Select a collection in the table to see its progress and start a run.")
        else:
            row = df.iloc[selected[0]]
            name, uid = row["Collection"], row["uid"]
            status = latest.get(uid, {}).get("status")
            in_progress = status in ("generating", "pending_review")

            with st.container(border=True):
                st.subheader(name)
                pipeline(STAGE_BY_STATUS.get(status, 0))

                if name not in rules_map:
                    st.info("This collection has no rules file yet. Add a YAML file to `rules/` "
                            f"with `collection: {name}` at the top. The agent only writes "
                            "assertions it can trace back to a rule.")
                elif in_progress:
                    st.warning("A run for this collection is waiting for review. "
                               "Finish it in the Review tab before starting another.")

                if st.button("Draft assertions", type="primary",
                             disabled=name not in rules_map or in_progress):
                    thread_id = str(uuid.uuid4())
                    db.create_run(thread_id, uid, name)
                    with st.spinner(f"Drafting assertions for {name} from {rules_map[name]}..."):
                        try:
                            graph.invoke({"collection_uid": uid,
                                          "rules_path": rules_map[name],
                                          "working_copy_uid": db.get_copy(uid) or ""},
                                         cfg(thread_id))
                        except Exception as e:
                            db.update_run(thread_id, status="failed")
                            st.error(f"Drafting failed: {e}. Check your API keys and rules file, then try again.")
                        else:
                            db.update_run(thread_id, status="pending_review")
                            flash(f"Assertions drafted for {name}. Open the Review tab to check them.")

# ---------------------------------------------------------------- review
with tab_review:
    pending = db.runs_with_status("pending_review")
    if not pending:
        st.info("Nothing to review. Pick a collection in the Collections tab and draft assertions.")
    else:
        options = {f'{r["collection_name"]}, started {r["started_at"]}': r for r in pending}
        run = options[st.selectbox("Run to review", list(options))]
        thread_id = run["thread_id"]
        payload, values = pending_payload(graph, thread_id)

        if not payload:
            st.warning("This run is no longer waiting for review. Refresh the page.")
        else:
            pipeline(2)
            requests_by_id = {r["id"]: r for r in values.get("requests", [])}
            assertions = payload["assertions"]

            def decision(i):
                return st.session_state.get(f"act_{thread_id}_{i}", "Approve")

            tally = Counter(decision(a["index"]) for a in assertions)
            n_ok, n_edit, n_rej = tally.get("Approve", 0), tally.get("Edit", 0), tally.get("Reject", 0)
            st.markdown(
                pill(f"{n_ok} approve", "#E6F2EC", "#1F5A40") + " "
                + pill(f"{n_edit} edit", "#FFF4DF", "#7A4F0A") + " "
                + pill(f"{n_rej} reject", "#FBE9E6", "#8C2F22"),
                unsafe_allow_html=True)
            st.caption("Everything starts as approved. Change only what needs fixing; "
                       "edits and rejections need a reason, which becomes feedback for evals.")

            groups = {}
            for a in assertions:
                groups.setdefault(a["request_id"], []).append(a)

            for req_id, group in groups.items():
                req = requests_by_id.get(req_id, {})
                method = req.get("method", "")
                st.markdown(
                    f'<div class="req-heading"><span class="method" style="color:'
                    f'{METHOD_COLORS.get(method, "#17212B")}">{method}</span>'
                    f'{html.escape(req.get("name", ""))}</div>', unsafe_allow_html=True)

                for a in group:
                    i = a["index"]
                    with st.container(border=True):
                        left, right = st.columns([5, 1])
                        left.markdown(f'**{html.escape(a["description"])}**<br>'
                                      f'<span class="rule">Rule: {html.escape(a["source_rule"])}</span>',
                                      unsafe_allow_html=True)
                        right.markdown(confidence_pill(a["confidence"]), unsafe_allow_html=True)

                        action = st.radio("Decision", ["Approve", "Edit", "Reject"], horizontal=True,
                                          key=f"act_{thread_id}_{i}", label_visibility="collapsed")
                        if action == "Edit":
                            st.text_area("Edited script", a["script"], height=130,
                                         key=f"scr_{thread_id}_{i}")
                        else:
                            st.code(a["script"], language="javascript")
                        if action != "Approve":
                            st.text_input("Reason", key=f"cmt_{thread_id}_{i}",
                                          placeholder="e.g. hardcoded values, duplicate check, wrong rule")

            st.divider()
            if st.button("Save review to Postman", type="primary"):
                missing = [a["index"] for a in assertions
                           if decision(a["index"]) != "Approve"
                           and not st.session_state.get(f'cmt_{thread_id}_{a["index"]}', "").strip()]
                if missing:
                    st.error(f"Add a reason for each edited or rejected assertion "
                             f"({len(missing)} missing).")
                else:
                    decisions = {}
                    for a in assertions:
                        i = a["index"]
                        act = decision(i).lower()
                        d = {"action": act}
                        if act == "edit":
                            d["script"] = st.session_state.get(f"scr_{thread_id}_{i}", a["script"])
                        comment = st.session_state.get(f"cmt_{thread_id}_{i}", "").strip()
                        if comment:
                            d["comment"] = comment
                        decisions[str(i)] = d

                    with st.spinner("Saving approved assertions to the Postman working copy..."):
                        final = graph.invoke(Command(resume=decisions), cfg(thread_id))

                    counts = Counter(a.status for a in final["assertions"])
                    summary = final.get("writeback_summary", {})
                    copy_uid = final.get("working_copy_uid")
                    db.save_copy(run["collection_uid"], copy_uid)
                    db.update_run(thread_id, status="completed",
                                  approved=counts.get("approved", 0),
                                  edited=counts.get("edited", 0),
                                  rejected=counts.get("rejected", 0),
                                  written=summary.get("assertions_written", 0),
                                  working_copy_uid=copy_uid)
                    flash(f'Saved {summary.get("assertions_written", 0)} assertions to '
                          f'{summary.get("requests_updated", 0)} requests in '
                          f'"{run["collection_name"]} [QA APIPilot]".')

# ---------------------------------------------------------------- history
with tab_history:
    runs = db.all_runs()
    if not runs:
        st.info("No runs yet. Your first completed review will show up here.")
    else:
        df = pd.DataFrame(runs)
        done = df[df["status"] == "completed"]
        reviewed = int(done[["approved", "edited", "rejected"]].sum().sum())
        overrides = int(done["edited"].sum() + done["rejected"].sum())

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Reviews completed", len(done))
        m2.metric("Assertions saved", int(done["written"].sum()))
        m3.metric("Human override rate", f"{overrides / reviewed * 100:.0f}%" if reviewed else "–",
                  help="Share of drafted assertions you edited or rejected. Lower means the agent needs less correcting.")
        m4.metric("Collections covered", done["collection_uid"].nunique())

        table = df[["collection_name", "status", "started_at", "approved", "edited", "rejected", "written"]].copy()
        table["status"] = table["status"].map(lambda s: STATUS.get(s, STATUS[None])[0])
        table.columns = ["Collection", "Status", "Started", "Approved", "Edited", "Rejected", "Saved"]
        st.dataframe(table, hide_index=True, use_container_width=True)

        if len(done) > 1:
            trend = done.sort_values("started_at").assign(
                override=lambda d: (d.edited + d.rejected) / (d.approved + d.edited + d.rejected) * 100)
            st.subheader("Override rate per review")
            st.line_chart(trend.set_index("started_at")["override"], y_label="% edited or rejected")

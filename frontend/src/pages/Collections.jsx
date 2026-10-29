import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "../api.js";
import { stageFor, formatDate, rememberWorkspace } from "../constants.js";
import Progress from "../components/Progress.jsx";
import StatusPill from "../components/StatusPill.jsx";

const FILTERS = [
  { key: "all", label: "All" },
  { key: "ready", label: "Has rules file" },
  { key: "review", label: "Waiting for review" },
];

export default function Collections() {
  const { workspaceId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [workspaces, setWorkspaces] = useState([]);
  const [collections, setCollections] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [selectedUid, setSelectedUid] = useState(null);
  const [starting, setStarting] = useState(false);
  const [flash, setFlash] = useState("");
  useEffect(() => {
    const msg = location.state?.flash;
    if (!msg) return;
    setFlash(msg);
    navigate(location.pathname, { replace: true, state: null });   // don't show it again on refresh
  }, [location.state, location.pathname, navigate]);
  useEffect(() => {
    if (!flash) return;
    const id = setTimeout(() => setFlash(""), 6000);
    return () => clearTimeout(id);
  }, [flash]);

  const load = useCallback(() => {
    return api.collections(workspaceId)
      .then((data) => { setCollections(data); setError(""); })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [workspaceId]);

  // New workspace: reset the view and load its collections
  useEffect(() => {
    rememberWorkspace(workspaceId);
    setLoading(true);
    setCollections([]);
    setSelectedUid(null);
    load();
  }, [workspaceId, load]);

  useEffect(() => {
    api.workspaces().then(setWorkspaces).catch(() => {});
  }, []);

  const workspace = workspaces.find((w) => w.id === workspaceId);

  // While a run is drafting, refresh every 3 s; jump to review when it is ready
  const drafting = collections.find((c) => c.status === "generating");
  useEffect(() => {
    if (!drafting) return;
    const id = setInterval(load, 3000);
    return () => clearInterval(id);
  }, [drafting, load]);

  const visible = useMemo(() => collections.filter((c) => {
    if (query && !c.name.toLowerCase().includes(query.toLowerCase())) return false;
    if (filter === "ready") return Boolean(c.rules_file);
    if (filter === "review") return c.status === "pending_review";
    return true;
  }), [collections, query, filter]);

  // One collection in the workspace: select it straight away
  useEffect(() => {
    if (!selectedUid && collections.length === 1) setSelectedUid(collections[0].uid);
  }, [collections, selectedUid]);

  const selected = collections.find((c) => c.uid === selectedUid);
  const readyCount = collections.filter((c) => c.rules_file).length;
  const waitingCount = collections.filter((c) => c.status === "pending_review").length;

  async function draft(mode = "draft", collection = selected) {
    setStarting(true);
    setSelectedUid(collection.uid);
    try {
      const res = await api.startRun(collection.uid, workspaceId, mode);
      navigate(`/review/${res.thread_id}`);   // go straight to the review; it waits there until ready
    } catch (e) {
      setError(e.message);
    } finally {
      setStarting(false);
    }
  }

  function statusSentence(c) {
    const run = c.last_run;
    switch (c.status) {
      case "completed":
        if (c.last_test?.status === "passed") return `All ${c.last_test.assertions_total} assertions passed in the last test run.`;
        if (c.last_test?.status === "failed") return `${c.last_test.assertions_failed} of ${c.last_test.assertions_total} assertions failed in the last test run. Open the results to see why.`;
        return `${run.approved + run.edited} assertions saved in Postman. Run tests to check them against the API.`;
      case "pending_review":
        return "Assertions are ready. Open the review to approve, edit or reject them.";
      case "generating":
        return run?.mode === "audit" ? "Loading the assertions saved in Postman..." : "The agent is drafting assertions from your rules...";
      case "save_failed":
        return "Your review is recorded but saving to Postman didn't finish. Retry the save.";
      case "failed":
        return "The last run failed. Check the API terminal, then try again.";
      default:
        return c.rules_file ? "Not tested yet. Draft assertions to get started." : "Needs a rules file before the agent can draft assertions.";
    }
  }

  // The one most useful next step for a row, so QA can act without opening the side panel
  function RowAction({ c }) {
    const stop = (e) => e.stopPropagation();
    const reviewPath = c.last_run ? `/review/${c.last_run.thread_id}` : null;
    if (c.status === "pending_review" || c.status === "save_failed") {
      return (
        <Link className="btn btn-sm btn-primary" to={reviewPath} onClick={stop}>
          {c.status === "save_failed" ? "Retry save" : "Open review"}
        </Link>
      );
    }
    if (c.status === "generating") {
      return <span className="muted small">{c.last_run?.mode === "audit" ? "Loading..." : "Drafting..."}</span>;
    }
    if (c.status === "completed") {
      if (c.last_test?.status === "running") {
        return <Link className="btn btn-sm" to={`/test-runs/${c.last_test.id}`} onClick={stop}>Running tests...</Link>;
      }
      return (
        <span className="row-actions">
          <button type="button" className="btn btn-sm" disabled={starting}
                  onClick={(e) => { stop(e); draft("audit", c); }}>
            Review assertions
          </button>
          <Link className="btn btn-sm btn-primary" to={`/run/${c.uid}?workspace=${workspaceId}`} onClick={stop}>
            Run tests
          </Link>
        </span>
      );
    }
    if (c.rules_file) {
      return (
        <button type="button" className="btn btn-sm btn-primary" disabled={starting}
                onClick={(e) => { stop(e); draft("draft", c); }}>
          Draft assertions
        </button>
      );
    }
    return <span className="muted small">Add rules first</span>;
  }

  return (
    <>
      <header className="page-head">
        <Link to="/" className="back-link">All workspaces</Link>
        <div className="head-row">
          <h1>{workspace?.name || "Collections"}</h1>
          {workspaces.length > 1 && (
            <div className="field ws-switch">
              <label className="field-label" htmlFor="ws-switch">Workspace</label>
              <select id="ws-switch" className="input" value={workspaceId}
                      onChange={(e) => navigate(`/workspaces/${e.target.value}`)}>
                {workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
              </select>
            </div>
          )}
        </div>
        <p className="lede">
          {loading ? "Loading collections in this workspace..." :
            `${collections.length} ${collections.length === 1 ? "collection" : "collections"}, ${readyCount} with a rules file, ${waitingCount} waiting for your review.`}
        </p>
      </header>

      {flash && <div className="notice notice-done" role="status">{flash}</div>}
      {error && <div className="notice notice-error" role="alert">{error}</div>}

      <div className="toolbar">
        <div className="field grow">
          <label className="field-label" htmlFor="search">Search collections</label>
          <input id="search" className="input" type="search" placeholder="Name contains..."
                 value={query} onChange={(e) => setQuery(e.target.value)} />
        </div>
        <div className="segmented" role="group" aria-label="Filter">
          {FILTERS.map((f) => (
            <button key={f.key} type="button" className={`seg ${filter === f.key ? "is-on seg-primary" : ""}`}
                    aria-pressed={filter === f.key} onClick={() => setFilter(f.key)}>
              {f.label}
            </button>
          ))}
        </div>
      </div>

      <div className="split">
        <div className="card table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Collection</th>
                <th scope="col">Rules File</th>
                <th scope="col">Status</th>
                <th scope="col">Last Updated</th>
                <th scope="col"><span className="sr-only">Action</span></th>
              </tr>
            </thead>
            <tbody>
              {visible.map((c) => (
                <tr key={c.uid} className={`clickable ${c.uid === selectedUid ? "is-selected" : ""}`}
                    onClick={() => setSelectedUid(c.uid)}>
                  <td>
                    <button type="button" className="row-button" onClick={() => setSelectedUid(c.uid)}
                            aria-pressed={c.uid === selectedUid}>
                      {c.name}
                    </button>
                  </td>
                  <td className={c.rules_file ? "text-done" : "text-error"}>{c.rules_file ? "Found" : "Missing"}</td>
                  <td><StatusPill status={c.status} /></td>
                  <td className="muted nowrap">{formatDate(c.updated_at)}</td>
                  <td className="nowrap action-cell"><RowAction c={c} /></td>
                </tr>
              ))}
              {!loading && visible.length === 0 && (
                <tr><td colSpan={5} className="empty">
                  {collections.length === 0
                    ? "This workspace has no collections yet. Pick another workspace."
                    : "No collections match. Clear the search or pick another filter."}
                </td></tr>
              )}
            </tbody>
          </table>
        </div>

        <aside className="card panel" aria-label="Selected collection">
          {!selected ? (
            <p className="muted">Click a collection to see where it is in the workflow.</p>
          ) : (
            <>
              <div>
                <h2 className="panel-title">{selected.name}</h2>
                <p className="panel-status">{statusSentence(selected)}</p>
              </div>

              <Progress stage={stageFor(selected)} layout="list" mode={selected.last_run?.mode} />

              <dl className="facts">
                <div>
                  <dt>Rules file</dt>
                  <dd>{selected.rules_file ? selected.rules_file.split(/[\\/]/).pop() : "Not added yet"}</dd>
                </div>
                {selected.last_run?.status === "completed" && (
                  <div>
                    <dt>Assertions in Postman</dt>
                    <dd>{selected.last_run.approved + selected.last_run.edited}</dd>
                  </div>
                )}
                {selected.last_test && (
                  <div>
                    <dt>Last test run</dt>
                    <dd>
                      <Link to={`/test-runs/${selected.last_test.id}`}>
                        {selected.last_test.status === "running" ? "Running..."
                          : selected.last_test.status === "error" ? "Couldn't finish"
                          : `${selected.last_test.assertions_total - selected.last_test.assertions_failed} passed, ${selected.last_test.assertions_failed} failed`}
                      </Link>
                    </dd>
                  </div>
                )}
              </dl>

              {!selected.rules_file && (
                <div className="notice">
                  Add a YAML file to <code>rules/</code> with <code>collection: {selected.name}</code> at the top.
                  The agent only writes assertions it can trace back to a rule.
                </div>
              )}


            </>
          )}
        </aside>
      </div>
    </>
  );
}

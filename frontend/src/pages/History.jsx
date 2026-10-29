import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import StatusPill from "../components/StatusPill.jsx";

export default function History() {
  const [runs, setRuns] = useState(null);
  const [tests, setTests] = useState([]);
  const [metrics, setMetrics] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api.runs(), api.metrics(), api.testRuns()])
      .then(([r, m, t]) => { setRuns(r); setMetrics(m); setTests(t); })
      .catch((e) => setError(e.message));
  }, []);

  if (error) return <div className="notice notice-error" role="alert">{error}</div>;
  if (!runs) return <p className="muted">Loading history...</p>;

  return (
    <>
      <header className="page-head">
        <h1>History</h1>
        <p className="lede">Every review, and how often you had to correct the agent.</p>
      </header>

      <dl className="stats">
        <div className="card stat"><dt>Reviews Completed</dt><dd>{metrics.reviews_completed}</dd></div>
        <div className="card stat"><dt>Assertions Saved</dt><dd>{metrics.assertions_saved}</dd></div>
        <div className="card stat">
          <dt>Human Override Rate</dt>
          <dd>{metrics.override_rate == null ? "–" : `${metrics.override_rate}%`}</dd>
          <p className="muted small">Share of drafted assertions you edited or rejected. Lower is better.</p>
        </div>
        <div className="card stat"><dt>Collections Covered</dt><dd>{metrics.collections_covered}</dd></div>
      </dl>

      <h2 className="section-title">Reviews</h2>
      <div className="card table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Collection</th><th scope="col">Status</th><th scope="col">Started</th>
              <th scope="col" className="num">Approved</th><th scope="col" className="num">Edited</th>
              <th scope="col" className="num">Rejected</th><th scope="col" className="num">Saved</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.thread_id}>
                <td>{r.collection_name}</td>
                <td><StatusPill status={r.status} /></td>
                <td className="muted nowrap">{r.started_at}</td>
                <td className="num">{r.approved}</td><td className="num">{r.edited}</td>
                <td className="num">{r.rejected}</td><td className="num">{r.written}</td>
              </tr>
            ))}
            {runs.length === 0 && <tr><td colSpan={7} className="empty">No runs yet. Your first review will show up here.</td></tr>}
          </tbody>
        </table>
      </div>

      <h2 className="section-title">Test Runs</h2>
      <div className="card table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Collection</th><th scope="col">Environment</th><th scope="col">Result</th>
              <th scope="col">Started</th><th scope="col" className="num">Passed</th><th scope="col" className="num">Failed</th>
              <th scope="col"><span className="sr-only">Details</span></th>
            </tr>
          </thead>
          <tbody>
            {tests.map((t) => (
              <tr key={t.id}>
                <td>{t.collection_name}</td>
                <td className="muted">{t.environment_name || "None"}</td>
                <td>
                  <span className={`pill pill-${t.status === "passed" ? "done" : t.status === "running" ? "waiting" : "error"}`}>
                    {t.status === "passed" ? "All passed" : t.status === "failed" ? "Failures" : t.status === "running" ? "Running" : "Couldn't finish"}
                  </span>
                </td>
                <td className="muted nowrap">{t.started_at}</td>
                <td className="num">{t.assertions_total - t.assertions_failed}</td>
                <td className="num">{t.assertions_failed}</td>
                <td><Link to={`/test-runs/${t.id}`}>View results</Link></td>
              </tr>
            ))}
            {tests.length === 0 && <tr><td colSpan={7} className="empty">No test runs yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </>
  );
}

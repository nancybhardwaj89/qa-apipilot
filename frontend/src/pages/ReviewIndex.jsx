import { useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { api } from "../api.js";

export default function ReviewIndex() {
  const [runs, setRuns] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api.runs("pending_review"), api.runs("save_failed")])
      .then(([a, b]) => setRuns([...b, ...a]))
      .catch((e) => setError(e.message));
  }, []);

  if (error) return <div className="notice notice-error" role="alert">{error}</div>;
  if (!runs) return <p className="muted">Loading runs...</p>;
  if (runs.length === 1) return <Navigate to={`/review/${runs[0].thread_id}`} replace />;

  return (
    <>
      <header className="page-head">
        <h1>Review</h1>
        <p className="lede">Runs waiting for you to approve, edit or reject their assertions.</p>
      </header>
      {runs.length === 0 ? (
        <div className="card empty-state">
          <p>Nothing to review right now.</p>
          <Link className="btn btn-primary" to="/">Pick a workspace</Link>
        </div>
      ) : (
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th scope="col">Collection</th><th scope="col">Started</th><th scope="col"></th></tr></thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.thread_id}>
                  <td>{r.collection_name}</td>
                  <td className="muted">{r.started_at}</td>
                  <td><Link to={`/review/${r.thread_id}`}>{r.status === "save_failed" ? "Retry save" : r.mode === "audit" ? "Review Saved Assertions" : "Review Assertions"}</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";

const TYPE_LABEL = { personal: "Personal", team: "Team", private: "Private", public: "Public", partner: "Partner" };

export default function Workspaces() {
  const [workspaces, setWorkspaces] = useState(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");

  useEffect(() => {
    api.workspaces().then(setWorkspaces).catch((e) => setError(e.message));
  }, []);

  const visible = useMemo(
    () => (workspaces || []).filter((w) => !query || w.name.toLowerCase().includes(query.toLowerCase())),
    [workspaces, query]
  );

  return (
    <>
      <header className="page-head">
        <h1>Workspaces</h1>
        <p className="lede">
          {workspaces
            ? `${workspaces.length} Postman workspaces. Pick one to see its collections.`
            : "Loading your Postman workspaces..."}
        </p>
      </header>

      {error && (
        <div className="notice notice-error" role="alert">
          Couldn't load workspaces: {error}. Check that the API is running on port 8000 and your Postman key is valid.
        </div>
      )}

      {workspaces && workspaces.length > 6 && (
        <div className="field">
          <label className="field-label" htmlFor="ws-search">Search workspaces</label>
          <input id="ws-search" className="input" type="search" placeholder="Name contains..."
                 value={query} onChange={(e) => setQuery(e.target.value)} />
        </div>
      )}

      {workspaces && (
        <ul className="ws-grid">
          {visible.map((w) => (
            <li key={w.id}>
              <Link className="card ws-card" to={`/workspaces/${w.id}`}>
                <span className="ws-name">{w.name}</span>
                <span className="muted small">{TYPE_LABEL[w.type] || w.type || "Workspace"}</span>
                <span className="ws-open">Open collections</span>
              </Link>
            </li>
          ))}
          {visible.length === 0 && <li className="muted">No workspaces match that search.</li>}
        </ul>
      )}
    </>
  );
}

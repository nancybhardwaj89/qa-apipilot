import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api.js";
import Progress from "../components/Progress.jsx";
import { lastWorkspacePath, lastEnvironment, rememberEnvironment } from "../constants.js";

export default function RunTests() {
  const { collectionUid } = useParams();
  const [params] = useSearchParams();
  const workspaceId = params.get("workspace") || undefined;
  const navigate = useNavigate();
  const [collection, setCollection] = useState(null);
  const [environments, setEnvironments] = useState(null);
  const [envUid, setEnvUid] = useState("");
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);

  useEffect(() => {
    Promise.all([api.collections(workspaceId), api.environments()])
      .then(([cols, envs]) => {
        setCollection(cols.find((c) => c.uid === collectionUid) || null);
        setEnvironments(envs);
        const remembered = lastEnvironment();
        const guess = envs.find((e) => e.uid === remembered) || envs.find((e) => /test|qa|stag/i.test(e.name));
        setEnvUid(guess ? guess.uid : "");
      })
      .catch((e) => setError(e.message));
  }, [collectionUid, workspaceId]);

  async function start() {
    setStarting(true);
    setError("");
    try {
      rememberEnvironment(envUid);
      const res = await api.startTestRun(collectionUid, workspaceId, envUid);
      navigate(`/test-runs/${res.id}`);
    } catch (e) {
      setError(e.message);
      setStarting(false);
    }
  }

  if (error && !collection) return <div className="notice notice-error" role="alert">{error}</div>;
  if (!environments) return <p className="muted">Loading...</p>;
  if (!collection) {
    return (
      <div className="card empty-state">
        <p>This collection wasn't found in the selected workspace.</p>
        <Link className="btn btn-primary" to={lastWorkspacePath()}>Back to collections</Link>
      </div>
    );
  }

  const saved = collection.last_run?.status === "completed"
    ? collection.last_run.approved + collection.last_run.edited : null;

  return (
    <>
      <header className="page-head">
        <Link to={lastWorkspacePath()} className="back-link">Back to collections</Link>
        <h1>Run Tests</h1>
        <p className="lede">
          Run every request in {collection.name} with Newman and check {saved != null ? `its ${saved} saved assertions` : "its assertions"}.
        </p>
      </header>

      <Progress stage={4} />

      <section className="card run-setup">
        <div className="field">
          <label className="field-label" htmlFor="env">Environment</label>
          <select id="env" className="input" value={envUid} onChange={(e) => setEnvUid(e.target.value)}>
            <option value="">No environment</option>
            {environments.map((e) => <option key={e.uid} value={e.uid}>{e.name}</option>)}
          </select>
          <span className="muted small">
            Supplies variables like baseUrl, username and password. Your Restful-Booker requests need the one with those values.
          </span>
        </div>

        <div className="notice">
          Requests run in collection order, including ones that create, change or delete data. Use a test
          environment, never production.
        </div>

        {error && <div className="notice notice-error" role="alert">{error}</div>}

        <div className="actions">
          <button type="button" className="btn btn-primary btn-lg" onClick={start} disabled={starting}>
            {starting ? "Starting..." : "Run tests"}
          </button>
          <Link className="btn" to={lastWorkspacePath()}>Cancel</Link>
        </div>
      </section>
    </>
  );
}

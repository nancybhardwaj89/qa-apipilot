import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api.js";
import Progress from "../components/Progress.jsx";
import { lastWorkspacePath } from "../constants.js";

const METHOD_CLASS = { GET: "m-get", POST: "m-post", PUT: "m-put", PATCH: "m-patch", DELETE: "m-delete" };

const statusTone = (code) => (!code ? "neutral" : code < 300 ? "done" : code < 400 ? "waiting" : "error");

export default function TestResults() {
  const { runId } = useParams();
  const [run, setRun] = useState(null);
  const [error, setError] = useState("");
  const [failuresOnly, setFailuresOnly] = useState(null);
  const [startingTriage, setStartingTriage] = useState(false);
  const navigate = useNavigate();

  async function triage() {
    setStartingTriage(true);
    try {
      await api.startTriage(runId);
      navigate(`/test-runs/${runId}/bugs`);
    } catch (e) {
      setError(e.message);
      setStartingTriage(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    let timer;
    async function load() {
      try {
        const r = await api.testRun(runId);
        if (cancelled) return;
        setRun(r);
        if (r.status === "running") timer = setTimeout(load, 2000);
      } catch (e) {
        if (!cancelled) setError(e.message);
      }
    }
    load();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [runId]);

  const results = run?.results ?? [];
  const failing = useMemo(
    () => results.filter((e) => e.request_error || e.assertions.some((a) => !a.passed)),
    [results]
  );
  const showFailuresOnly = failuresOnly ?? failing.length > 0;
  const visible = showFailuresOnly ? failing : results;

  if (error) return <div className="notice notice-error" role="alert">{error}</div>;
  if (!run) return <p className="muted">Loading results...</p>;

  const head = (
    <header className="page-head">
      <Link to={lastWorkspacePath()} className="back-link">Back to collections</Link>
      <h1>Test Results</h1>
      <p className="lede">
        {run.collection_name}{run.environment_name ? ` against ${run.environment_name}` : " with no environment"}, started {run.started_at}
      </p>
    </header>
  );

  if (run.status === "running") {
    return (
      <>
        {head}
        <Progress stage={4} />
        <div className="card preparing" role="status" aria-live="polite">
          <div className="strong">Running {run.collection_name} with Newman...</div>
          <div className="loading-bar" aria-hidden="true"><span /></div>
          <p className="muted small">Results appear here as soon as the run finishes, usually within a few seconds.</p>
        </div>
      </>
    );
  }

  if (run.status === "error") {
    return (
      <>
        {head}
        <Progress stage={4} />
        <div className="notice notice-error" role="alert">The test run couldn't finish: {run.error}</div>
        <div className="actions">
          <Link className="btn btn-primary" to={`/run/${run.collection_uid}`}>Try again</Link>
        </div>
      </>
    );
  }

  const passed = run.assertions_total - run.assertions_failed;
  const allGood = run.status === "passed";

  return (
    <>
      {head}
      <Progress stage={allGood || run.triage_status === "done" ? 6 : 5} />

      <section className={`card verdict ${allGood ? "verdict-pass" : "verdict-fail"}`}>
        <div className="verdict-head">
          <div>
            <div className="verdict-title">
              {allGood
                ? `All ${run.assertions_total} assertions passed`
                : `${run.assertions_failed} of ${run.assertions_total} assertions failed`}
            </div>
            <div className="muted small">
              {allGood
                ? "Every request behaved as your saved assertions expect."
                : "Each failure is a real bug, a wrong assertion, or a data or environment problem. Step 6 sorts them out with you."}
            </div>
          </div>
          <Link className="btn" to={`/run/${run.collection_uid}`}>Run again</Link>
        </div>
        <dl className="summary-stats">
          <div><dt>Requests</dt><dd>{run.requests}</dd></div>
          <div><dt>Assertions</dt><dd>{run.assertions_total}</dd></div>
          <div><dt>Passed</dt><dd className="text-done">{passed}</dd></div>
          <div><dt>Failed</dt><dd className="text-error">{run.assertions_failed}</dd></div>
          <div><dt>Duration</dt><dd>{(run.duration_ms / 1000).toFixed(1)} s</dd></div>
        </dl>
      </section>

      {!allGood && (
        <section className="card next-step">
          {run.triage_status === "done" ? (
            <>
              <div>
                <div className="strong">Bugs confirmed</div>
                <div className="muted small">
                  {run.bugs.filter((b) => b.action === "bug").length} logged in Jira,{" "}
                  {run.bugs.filter((b) => b.action === "comment").length} added to existing bugs,{" "}
                  {run.bugs.filter((b) => b.action === "not_bug").length} marked not a bug.
                </div>
              </div>
              <Link className="btn" to={`/test-runs/${runId}/bugs`}>See bugs</Link>
            </>
          ) : (
            <>
              <div>
                <div className="strong">Step 6: Confirm Bugs in Jira</div>
                <div className="muted small">
                  The agent sorts each failure into bug, wrong assertion, environment or test-data problem.
                  You confirm every one before anything is created in Jira.
                </div>
              </div>
              {run.triage_status === "triaging" || run.triage_status === "pending_confirm" ? (
                <Link className="btn btn-primary" to={`/test-runs/${runId}/bugs`}>Continue</Link>
              ) : (
                <button type="button" className="btn btn-primary" onClick={triage} disabled={startingTriage}>
                  {startingTriage ? "Starting..." : run.triage_status === "failed" ? "Try triage again" : "Triage failures"}
                </button>
              )}
            </>
          )}
        </section>
      )}

      {failing.length > 0 && (
        <div className="segmented" role="group" aria-label="Show">
          <button type="button" className={`seg ${showFailuresOnly ? "is-on seg-primary" : ""}`}
                  aria-pressed={showFailuresOnly} onClick={() => setFailuresOnly(true)}>
            Failures only ({failing.length})
          </button>
          <button type="button" className={`seg ${!showFailuresOnly ? "is-on seg-primary" : ""}`}
                  aria-pressed={!showFailuresOnly} onClick={() => setFailuresOnly(false)}>
            All requests ({results.length})
          </button>
        </div>
      )}

      <div className="cards">
        {visible.map((e, i) => {
          const ok = e.assertions.filter((a) => a.passed).length;
          return (
            <article key={`${e.request_id}-${i}`} className="card result">
              <div className="result-head">
                <h2 className="group-title">
                  <span className={`method ${METHOD_CLASS[e.method] || ""}`}>{e.method}</span>{e.name}
                </h2>
                <div className="result-meta">
                  {e.status_code != null && (
                    <span className={`pill pill-${statusTone(e.status_code)}`}>{e.status_code} {e.status_text}</span>
                  )}
                  {e.response_time != null && <span className="muted small">{e.response_time} ms</span>}
                  <span className={`strong ${ok === e.assertions.length ? "text-done" : "text-error"}`}>
                    {ok}/{e.assertions.length} passed
                  </span>
                </div>
              </div>
              <p className="muted small result-url">{e.url}</p>

              {e.request_error && <div className="notice notice-error">Request failed: {e.request_error}</div>}

              <ul className="checks">
                {e.assertions.map((a, j) => (
                  <li key={j} className={a.passed ? "check-pass" : "check-fail"}>
                    <span className="check-icon" aria-hidden="true">{a.passed ? "✓" : "✗"}</span>
                    <span>
                      <span className="sr-only">{a.passed ? "Passed: " : "Failed: "}</span>
                      {a.name}
                      {a.error && <span className="check-error">{a.error}</span>}
                    </span>
                  </li>
                ))}
                {e.assertions.length === 0 && <li className="muted small">No assertions on this request.</li>}
              </ul>

              {e.response_excerpt && (
                <details className="excerpt">
                  <summary>Response body</summary>
                  <pre className="code-block">{e.response_excerpt}</pre>
                </details>
              )}
            </article>
          );
        })}
      </div>
    </>
  );
}

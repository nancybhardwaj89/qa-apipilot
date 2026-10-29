import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api.js";
import Progress from "../components/Progress.jsx";
import { lastWorkspacePath } from "../constants.js";

const METHOD_CLASS = { GET: "m-get", POST: "m-post", PUT: "m-put", PATCH: "m-patch", DELETE: "m-delete" };
const LABELS = {
  defect: { text: "Bug", tone: "error" },
  bad_assertion: { text: "Wrong assertion", tone: "waiting" },
  environment: { text: "Environment problem", tone: "neutral" },
  test_data: { text: "Test data problem", tone: "neutral" },
  inconclusive: { text: "Not sure", tone: "neutral" },
};
const CATEGORIES = [
  { key: "bad_assertion", text: "Wrong assertion" },
  { key: "environment", text: "Environment problem" },
  { key: "test_data", text: "Test data problem" },
  { key: "other", text: "Other" },
];
const SEVERITIES = ["critical", "major", "minor", "trivial"];
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

// Link a bug that was created without a story (or whose link failed)
function LinkStoryForm({ runId, outcome, onLinked }) {
  const [story, setStory] = useState(outcome.story || "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function link() {
    setBusy(true);
    setErr("");
    try {
      onLinked(await api.linkBug(runId, outcome.index, story));
    } catch (e) {
      setErr(e.message);
      setBusy(false);
    }
  }
  return (
    <div className="link-form">
      <span className="text-error small">{outcome.story ? `Couldn't link to ${outcome.story}` : "Not linked"}</span>
      <div className="link-row">
        <label className="sr-only" htmlFor={`link-${outcome.index}`}>Story key for {outcome.key}</label>
        <input id={`link-${outcome.index}`} className="input story-input" placeholder="Story key" value={story}
               onChange={(e) => setStory(e.target.value.toUpperCase())} />
        <button type="button" className="btn btn-sm" onClick={link} disabled={busy || !story.trim()}>
          {busy ? "Linking..." : "Link"}
        </button>
      </div>
      {err && <span className="text-error small">{err}</span>}
    </div>
  );
}

// What the agent suggests, expressed as a decision QA can accept
function suggestion(it) {
  if (it.label === "defect") {
    return it.existing_bug
      ? { action: "comment" }
      : { action: "bug", title: it.bug_title, severity: it.severity, story: it.story || "" };
  }
  return { action: "not_bug", category: it.label === "inconclusive" ? "other" : it.label, comment: "" };
}

export default function ConfirmBugs() {
  const { runId } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [decisions, setDecisions] = useState({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let timer;
    async function load() {
      try {
        const d = await api.triage(runId);
        if (cancelled) return;
        setData(d);
        if (d.run.triage_status === "triaging") timer = setTimeout(load, 2500);
      } catch (e) {
        if (!cancelled) setError(e.message);
      }
    }
    load();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [runId]);

  const items = useMemo(() => data?.items ?? [], [data]);
  const decided = items.filter((it) => decisions[it.index]?.action).length;
  const bugCount = items.filter((it) => decisions[it.index]?.action === "bug").length;
  const commentCount = items.filter((it) => decisions[it.index]?.action === "comment").length;

  const setDecision = (i, d) => setDecisions((prev) => ({ ...prev, [i]: { ...prev[i], ...d } }));

  function acceptAll() {
    const next = {};
    items.forEach((it) => {
      const s = suggestion(it);
      next[it.index] = s.action === "not_bug" ? { ...s, comment: `Agreed with triage: ${it.reason}` } : s;
    });
    setDecisions(next);
  }

  async function submit(retry = false) {
    if (!retry) {
      if (decided < items.length) { setError("Decide on every failure first."); return; }
      const missingTitle = items.find((it) => decisions[it.index].action === "bug" && !decisions[it.index].title?.trim());
      if (missingTitle) { setError("Every bug needs a title."); return; }
      const missingReason = items.find((it) => decisions[it.index].action === "not_bug" && !decisions[it.index].comment?.trim());
      if (missingReason) { setError("Add a reason for each failure marked 'Not a bug'."); return; }
    }
    setSaving(true);
    setError("");
    try {
      await api.confirmBugs(runId, retry ? {} : decisions);
      setData(await api.triage(runId));
    } catch (e) {
      setError(e.message);
      setData(await api.triage(runId).catch(() => data));
    } finally {
      setSaving(false);
    }
  }

  if (error && !data) return <div className="notice notice-error" role="alert">{error}</div>;
  if (!data) return <p className="muted">Loading...</p>;
  const { run } = data;

  const head = (
    <header className="page-head">
      <Link to={`/test-runs/${runId}`} className="back-link">Back to test results</Link>
      <h1>Confirm Bugs</h1>
      <p className="lede">
        {plural(run.assertions_failed, "failed assertion", "failed assertions")} from {run.collection_name}
        {run.environment_name ? ` (${run.environment_name})` : ""}
        {run.triage_status === "done"
          ? `, reviewed on ${run.triaged_at || run.started_at}.`
          : run.triage_status === "triaging"
            ? ". The agent is sorting them now."
            : ". The agent suggests a category for each; you decide what goes to Jira."}
      </p>
    </header>
  );

  if (run.triage_status === "triaging") {
    return (
      <>
        {head}
        <Progress stage={5} />
        <div className="card preparing" role="status" aria-live="polite">
          <div className="strong">Triaging failures...</div>
          <div className="loading-bar" aria-hidden="true"><span /></div>
          <p className="muted small">The agent compares each failure with your rules and checks Jira for bugs already reported.</p>
        </div>
      </>
    );
  }

  if (run.triage_status === "failed") {
    return (
      <>
        {head}
        <Progress stage={5} />
        <div className="notice notice-error" role="alert">Triage couldn't finish: {run.triage_error}</div>
        <div className="actions"><Link className="btn btn-primary" to={`/test-runs/${runId}`}>Back to results</Link></div>
      </>
    );
  }

  // ---------------------------------------------------------------- done: what happened in Jira
  if (run.triage_status === "done") {
    const outcomes = data.outcomes;
    return (
      <>
        {head}
        <Progress stage={6} />
        <section className="card verdict verdict-pass">
          <div className="verdict-title">Done. Jira is up to date.</div>
          <div className="muted small">
            {plural(outcomes.filter((o) => o.action === "bug").length, "new bug", "new bugs")},{" "}
            {plural(outcomes.filter((o) => o.action === "comment").length, "update to an existing bug", "updates to existing bugs")},{" "}
            {outcomes.filter((o) => o.action === "not_bug").length} marked not a bug.
          </div>
        </section>
        <div className="card table-wrap">
          <table className="table">
            <thead><tr><th scope="col">Request</th><th scope="col">Assertion</th><th scope="col">Outcome</th><th scope="col">Linked Story</th></tr></thead>
            <tbody>
              {outcomes.map((o) => (
                <tr key={o.index}>
                  <td>{o.request_name}</td>
                  <td>{o.assertion}</td>
                  <td>
                    {o.action === "bug" && <a href={o.url} target="_blank" rel="noreferrer">New bug {o.key}</a>}
                    {o.action === "comment" && <a href={o.url} target="_blank" rel="noreferrer">Added to {o.key}</a>}
                    {o.action === "not_bug" && <span className="muted">Not a bug ({(CATEGORIES.find((c) => c.key === o.category)?.text || "other").toLowerCase()})</span>}
                  </td>
                  <td>
                    {o.action !== "bug" ? <span className="muted">-</span>
                      : o.linked ? <a href={`${data.jira_url}/browse/${o.story}`} target="_blank" rel="noreferrer">{o.story}</a>
                      : <LinkStoryForm runId={runId} outcome={o} onLinked={(u) => setData((prev) => ({
                          ...prev, outcomes: prev.outcomes.map((x) => (x.index === u.index ? u : x)) }))} />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="actions">
          <Link className="btn btn-primary" to={lastWorkspacePath()}>Back to collections</Link>
          <Link className="btn" to={`/test-runs/${runId}`}>Back to test results</Link>
        </div>
      </>
    );
  }

  // ---------------------------------------------------------------- Gate 2
  return (
    <>
      {head}
      <Progress stage={5} />

      {data.can_retry && (
        <div className="notice notice-error" role="alert">
          Your decisions are recorded, but creating the bugs in Jira didn't finish.{" "}
          <button type="button" className="btn btn-sm" onClick={() => submit(true)} disabled={saving}>Retry</button>
        </div>
      )}

      <section className="card review-summary">
        <div className="summary-head">
          <div>
            <div className="summary-count"><strong>{decided}</strong> of {items.length} decided</div>
            <div className="muted small">Nothing is created in Jira until you confirm all of them.</div>
          </div>
          <button type="button" className="btn btn-sm" onClick={acceptAll}>Accept all suggestions</button>
        </div>
        <dl className="summary-stats">
          {Object.entries(LABELS).map(([k, v]) => (
            <div key={k}><dt>Suggested: {v.text}</dt><dd>{items.filter((it) => it.label === k).length}</dd></div>
          ))}
        </dl>
      </section>

      <div className="cards">
        {items.map((it) => {
          const d = decisions[it.index] || {};
          const label = LABELS[it.label] || LABELS.inconclusive;
          const pick = (action) => {
            const s = suggestion(it);
            if (action === "bug") setDecision(it.index, { action, title: d.title || it.bug_title, severity: d.severity || it.severity, story: d.story ?? (it.story || "") });
            else if (action === "not_bug") setDecision(it.index, { action, category: d.category || (s.category ?? "other") });
            else setDecision(it.index, { action });
          };
          return (
            <article key={it.index} className={`card result bug-card ${d.action ? `is-${d.action}` : ""}`}>
              <div className="result-head">
                <h2 className="group-title">
                  <span className={`method ${METHOD_CLASS[it.method] || ""}`}>{it.method}</span>{it.request_name}
                </h2>
                <div className="result-meta">
                  {it.status_code != null && <span className="pill pill-neutral">Status {it.status_code}</span>}
                  {it.story
                    ? <a className="pill pill-neutral story-chip" href={`${data.jira_url}/browse/${it.story}`} target="_blank" rel="noreferrer">Story {it.story}</a>
                    : <span className="muted small">No linked story</span>}
                </div>
              </div>

              <div>
                <div className="strong">{it.assertion}</div>
                {it.error && <span className="check-error">{it.error}</span>}
              </div>

              <div className="ai-box">
                <span className={`pill pill-${label.tone}`}>Suggested: {label.text}</span>
                <span className="muted small">{Math.round(it.confidence * 100)}% confident</span>
                <p className="small">{it.reason}</p>
              </div>

              {it.existing_bug && (
                <div className="notice">
                  Already reported as <a href={it.existing_bug.url} target="_blank" rel="noreferrer">{it.existing_bug.key}</a>{" "}
                  ({it.existing_bug.status}): {it.existing_bug.summary}
                </div>
              )}

              <div className="segmented" role="group" aria-label="Decision">
                <button type="button" className={`seg seg-reject ${d.action === "bug" ? "is-on" : ""}`}
                        aria-pressed={d.action === "bug"} onClick={() => pick("bug")}>Log new bug</button>
                {it.existing_bug && (
                  <button type="button" className={`seg seg-edit ${d.action === "comment" ? "is-on" : ""}`}
                          aria-pressed={d.action === "comment"} onClick={() => pick("comment")}>Add to {it.existing_bug.key}</button>
                )}
                <button type="button" className={`seg seg-approve ${d.action === "not_bug" ? "is-on" : ""}`}
                        aria-pressed={d.action === "not_bug"} onClick={() => pick("not_bug")}>Not a bug</button>
              </div>

              {d.action === "bug" && (
                <div className="bug-form">
                  <div className="field grow">
                    <label className="field-label" htmlFor={`title-${it.index}`}>Bug title</label>
                    <input id={`title-${it.index}`} className="input" value={d.title || ""}
                           onChange={(e) => setDecision(it.index, { title: e.target.value })} />
                  </div>
                  <div className="field">
                    <label className="field-label" htmlFor={`sev-${it.index}`}>Severity</label>
                    <select id={`sev-${it.index}`} className="input" value={d.severity || "major"}
                            onChange={(e) => setDecision(it.index, { severity: e.target.value })}>
                      {SEVERITIES.map((s) => <option key={s} value={s}>{cap(s)}</option>)}
                    </select>
                  </div>
                  <div className="field">
                    <label className="field-label" htmlFor={`story-${it.index}`}>Link to story</label>
                    <input id={`story-${it.index}`} className="input story-input" value={d.story || ""} placeholder="e.g. RB-1"
                           onChange={(e) => setDecision(it.index, { story: e.target.value.toUpperCase() })} />
                  </div>
                  <p className="muted small full">
                    {d.story?.trim()
                      ? `Will be created in Jira and linked to ${d.story.trim()}, with steps to reproduce and the response as evidence.`
                      : "No story set, so the bug won't be linked. Enter a story key, or add jira_story to this request in your rules file so it's filled in next time."}
                  </p>
                </div>
              )}

              {d.action === "comment" && (
                <p className="muted small">A comment with this run's evidence will be added to {it.existing_bug.key}. No duplicate is created.</p>
              )}

              {d.action === "not_bug" && (
                <div className="bug-form">
                  <div className="field">
                    <label className="field-label" htmlFor={`cat-${it.index}`}>What is it instead?</label>
                    <select id={`cat-${it.index}`} className="input" value={d.category || "other"}
                            onChange={(e) => setDecision(it.index, { category: e.target.value })}>
                      {CATEGORIES.map((c) => <option key={c.key} value={c.key}>{c.text}</option>)}
                    </select>
                  </div>
                  <div className="field grow">
                    <label className="field-label" htmlFor={`why-${it.index}`}>Reason</label>
                    <input id={`why-${it.index}`} className="input" value={d.comment || ""}
                           placeholder="e.g. assertion is stricter than the rules, data was reset"
                           onChange={(e) => setDecision(it.index, { comment: e.target.value })} />
                  </div>
                </div>
              )}

              {it.response_excerpt && (
                <details className="excerpt">
                  <summary>Response body</summary>
                  <pre className="code-block">{it.response_excerpt}</pre>
                </details>
              )}
            </article>
          );
        })}
      </div>

      {error && <div className="notice notice-error" role="alert">{error}</div>}

      <div className="card save-bar">
        <div>
          <div className="strong">{decided < items.length ? `${items.length - decided} still to decide` : "Ready for Jira"}</div>
          <div className="muted small">
            {plural(bugCount, "new bug", "new bugs")}{commentCount ? `, ${commentCount} ${commentCount === 1 ? "update" : "updates"} to existing bugs` : ""} will be sent to Jira.
          </div>
        </div>
        <button type="button" className="btn btn-primary btn-lg" onClick={() => submit(false)}
                disabled={saving || decided < items.length}>
          {saving ? "Sending to Jira..." : bugCount + commentCount ? `Confirm and send to Jira` : "Confirm"}
        </button>
      </div>
    </>
  );
}

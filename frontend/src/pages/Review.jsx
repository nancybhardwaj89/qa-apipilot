import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api.js";
import Progress from "../components/Progress.jsx";
import { lastWorkspacePath } from "../constants.js";
import AssertionCard from "../components/AssertionCard.jsx";

const METHOD_CLASS = { GET: "m-get", POST: "m-post", PUT: "m-put", PATCH: "m-patch", DELETE: "m-delete" };
const STATUS_TO_ACTION = { approved: "approve", edited: "edit", rejected: "reject" };

export default function Review() {
  const { threadId } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [decisions, setDecisions] = useState({});          // open (unsaved) assertions only
  const [activeGroup, setActiveGroup] = useState(null);
  const [focus, setFocus] = useState(0);
  const [saving, setSaving] = useState(false);
  const [preparing, setPreparing] = useState(null);         // run row while the agent is still working
  const [reloadKey, setReloadKey] = useState(0);
  const [notice, setNotice] = useState("");
  const [progressState, setProgressState] = useState("idle");
  const cardRefs = useRef({});
  const skipAutosave = useRef(true);

  // Load the review; wait here while the run is still loading or drafting
  useEffect(() => {
    let cancelled = false;
    let timer;
    async function check() {
      try {
        const run = await api.run(threadId);
        if (cancelled) return;
        if (run.status === "generating") {
          setPreparing(run);
          timer = setTimeout(check, 2000);
          return;
        }
        setPreparing(null);
        if (run.status === "failed") {
          setError("The agent couldn't prepare this review. Check the API terminal for the error, then try again.");
          return;
        }
        const d = await api.review(threadId);
        if (cancelled) return;
        setData(d);
        if (d.save_failed) return;

        const initial = {};
        const audit = d.run.mode === "audit";
        d.groups.forEach((g) => g.assertions.forEach((a) => {
          // In audit mode everything is already in Postman: start as "keep", QA only marks changes
          if (!a.saved) initial[a.index] = d.draft?.[a.index] || { action: audit ? "approve" : "pending" };
        }));
        skipAutosave.current = true;
        setDecisions(initial);
        // Open the first request that still needs work (keep the current one if it does)
        setActiveGroup((current) => {
          const stillOpen = (g) => g.assertions.some((a) => !a.saved);
          const cur = d.groups.find((g) => g.request_id === current);
          if (cur && stillOpen(cur)) return current;
          return (d.groups.find(stillOpen) || d.groups[0])?.request_id ?? null;
        });
        setFocus(0);
      } catch (e) {
        if (!cancelled) setError(e.message);
      }
    }
    check();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [threadId, reloadKey]);

  // Autosave decisions a moment after each change
  useEffect(() => {
    if (!data || data.save_failed) return;
    if (skipAutosave.current) { skipAutosave.current = false; return; }
    setProgressState("saving");
    const id = setTimeout(() => {
      const decided = Object.fromEntries(Object.entries(decisions).filter(([, d]) => d.action !== "pending"));
      api.saveDraft(threadId, decided)
        .then(() => setProgressState("saved"))
        .catch(() => setProgressState("error"));
    }, 700);
    return () => clearTimeout(id);
  }, [decisions]);   // eslint-disable-line react-hooks/exhaustive-deps

  const groups = data?.groups ?? [];
  const group = groups.find((g) => g.request_id === activeGroup);
  const groupSaved = group ? group.assertions.every((a) => a.saved) : false;
  const openCards = group ? group.assertions.filter((a) => !a.saved) : [];

  const info = (g) => {
    const savedCount = g.assertions.filter((a) => a.saved).length;
    const open = g.assertions.filter((a) => !a.saved);
    const decided = open.filter((a) => decisions[a.index] && decisions[a.index].action !== "pending").length;
    return {
      total: g.assertions.length,
      done: savedCount + decided,
      saved: savedCount === g.assertions.length,
      readyToSave: open.length > 0 && decided === open.length,
    };
  };

  const tally = useMemo(() => {
    const t = { approve: 0, edit: 0, reject: 0, pending: 0, saved: 0, total: 0 };
    groups.forEach((g) => g.assertions.forEach((a) => {
      t.total += 1;
      if (a.saved) {
        t.saved += 1;
        const act = STATUS_TO_ACTION[a.status];
        if (act) t[act] += 1;
      } else {
        t[decisions[a.index]?.action || "pending"] += 1;
      }
    }));
    t.reviewed = t.total - t.pending;
    return t;
  }, [groups, decisions]);

  const setDecision = (index, d) => setDecisions((prev) => ({ ...prev, [index]: d }));

  function approveRemaining(g) {
    setDecisions((prev) => {
      const next = { ...prev };
      g.assertions.forEach((a) => {
        if (!a.saved && next[a.index]?.action === "pending") next[a.index] = { action: "approve" };
      });
      return next;
    });
  }

  function openGroup(id) {
    setActiveGroup(id);
    setFocus(0);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function focusCard(i) {
    setFocus(i);
    const a = openCards[i];
    if (a) cardRefs.current[a.index]?.scrollIntoView({ block: "center", behavior: "smooth" });
  }

  // Keyboard review: J/K move, A/E/R decide. Ignored while typing in a field.
  useEffect(() => {
    function onKey(e) {
      if (["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
      if (e.metaKey || e.ctrlKey || e.altKey || !openCards.length) return;
      const key = e.key.toLowerCase();
      if (key === "j" || key === "k") {
        e.preventDefault();
        focusCard(Math.min(Math.max(focus + (key === "j" ? 1 : -1), 0), openCards.length - 1));
      }
      const actions = { a: "approve", e: "edit", r: "reject" };
      if (actions[key]) {
        e.preventDefault();
        const a = openCards[focus];
        setDecision(a.index, { ...decisions[a.index], action: actions[key] });
        if (actions[key] === "approve") {
          const nextPending = openCards.findIndex((v, i) => i > focus && decisions[v.index]?.action === "pending");
          if (nextPending !== -1) focusCard(nextPending);
        }
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [openCards, focus, decisions]);   // eslint-disable-line react-hooks/exhaustive-deps

  async function discard() {
    const msg = tally.saved
      ? `Discard the rest of this review? The ${tally.saved} assertions already saved stay in Postman.`
      : "Discard this review? Nothing in Postman will change.";
    if (!window.confirm(msg)) return;
    try {
      await api.cancelRun(threadId);
      navigate(lastWorkspacePath(), { state: { flash: "Review discarded. Nothing more was changed in Postman." } });
    } catch (e) {
      setError(e.message);
    }
  }

  function afterSave(res, savedNames) {
    if (res.status === "pending_review") {
      setNotice(`${savedNames ? `${savedNames} saved to Postman. ` : ""}${res.remaining} ${res.remaining === 1 ? "assertion is" : "assertions are"} left to review. Saved requests stay listed with a ✓ so you can check them.`);
      setSaving(false);
      setData(null);
      setReloadKey((k) => k + 1);
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }
    navigate(lastWorkspacePath(), {
      state: {
        flash: `Review complete. ${res.writeback.assertions_written} assertions are in "${res.writeback.target}". A backup was saved before each write.`,
      },
    });
  }

  async function closeWithoutChanges() {
    try {
      await api.cancelRun(threadId);
      navigate(lastWorkspacePath(), { state: { flash: `No changes made. ${data.run.collection_name} is unchanged in Postman.` } });
    } catch (e) {
      setError(e.message);
    }
  }

  async function save() {
    const ready = groups.filter((g) => info(g).readyToSave);
    const unfinished = data.run.mode === "audit" ? [] : groups.filter((g) => !info(g).saved && !info(g).readyToSave);
    if (!ready.length) {
      setError("Finish reviewing at least one request before saving.");
      return;
    }
    if (unfinished.length) {
      const names = unfinished.map((g) => g.name).join(", ");
      const ok = window.confirm(
        `Save ${ready.map((g) => g.name).join(", ")} to Postman now?\n\n` +
        `Still to finish: ${names}. ${unfinished.length === 1 ? "It stays" : "They stay"} in this review with ` +
        "your progress kept, and nothing changes for them in Postman until you save them too."
      );
      if (!ok) return;
    }
    const readyIds = new Set(ready.flatMap((g) => g.assertions.filter((a) => !a.saved).map((a) => String(a.index))));
    const toSend = Object.fromEntries(Object.entries(decisions).filter(([i]) => readyIds.has(i)));
    const missing = Object.values(toSend).filter((d) => d.action !== "approve" && !d.comment?.trim());
    if (missing.length) {
      setError(`Add a reason for each edited or rejected assertion (${missing.length} missing).`);
      return;
    }
    setSaving(true);
    setError("");
    try {
      const res = await api.submitReview(threadId, toSend);
      afterSave(res, ready.map((g) => g.name).join(", "));
    } catch (e) {
      setError(e.message);
      setSaving(false);
    }
  }

  // ---------------------------------------------------------------- states before the review
  if (error && !data) {
    return (
      <div className="card empty-state">
        <p>{error}</p>
        <Link className="btn btn-primary" to="/review">Back to review list</Link>
      </div>
    );
  }
  if (preparing) {
    const audit = preparing.mode === "audit";
    return (
      <>
        <header className="page-head">
          <Link to={lastWorkspacePath()} className="back-link">Back to collections</Link>
          <h1>{audit ? "Loading Saved Assertions" : "Drafting Assertions"}</h1>
          <p className="lede">
            {audit
              ? `Reading the assertions saved in ${preparing.collection_name}. This takes a few seconds.`
              : `The agent is drafting assertions for ${preparing.collection_name} from your rules file. This can take up to a minute.`}
          </p>
        </header>
        <Progress stage={1} mode={preparing.mode} />
        <div className="card preparing" role="status" aria-live="polite">
          <div className="loading-bar" aria-hidden="true"><span /></div>
          <p className="muted small">The review opens here automatically when it's ready. You can leave this page; it will wait in Review.</p>
        </div>
      </>
    );
  }
  if (!data) return <p className="muted">Loading assertions...</p>;

  if (data.save_failed) {
    async function retry() {
      setSaving(true);
      setError("");
      try {
        afterSave(await api.retrySave(threadId), "");
      } catch (e) {
        setError(e.message);
        setSaving(false);
      }
    }
    return (
      <>
        <header className="page-head">
          <Link to={lastWorkspacePath()} className="back-link">Back to collections</Link>
          <h1>Save to Postman Failed</h1>
          <p className="lede">
            Your review of {data.run.collection_name} is recorded, but writing the assertions to Postman didn't finish.
            Fix the cause, then retry. Nothing needs to be reviewed again.
          </p>
        </header>
        <Progress stage={3} />
        {(error || data.error) && <div className="notice notice-error" role="alert">{error || data.error}</div>}
        <div className="card save-bar">
          <div className="muted small">Common causes: the API server restarted mid-save, an expired Postman key, or no edit access to this collection.</div>
          <button type="button" className="btn btn-primary btn-lg" onClick={retry} disabled={saving}>
            {saving ? "Retrying..." : "Retry save"}
          </button>
        </div>
      </>
    );
  }

  const isAudit = data.run.mode === "audit";

  if (tally.total === 0) {
    return (
      <>
        <header className="page-head">
          <Link to={lastWorkspacePath()} className="back-link">Back to collections</Link>
          <h1>{isAudit ? "No Saved Assertions Found" : "No Assertions Drafted"}</h1>
          <p className="lede">
            {isAudit
              ? `${data.run.collection_name} has no QA APIPilot assertions in Postman yet. Draft assertions first.`
              : "The agent couldn't match any rule in your rules file to these requests. Check the request names in the rules file."}
          </p>
        </header>
        {error && <div className="notice notice-error" role="alert">{error}</div>}
        <div className="actions">
          <button type="button" className="btn btn-primary" onClick={discard}>Discard this review</button>
        </div>
      </>
    );
  }

  // ---------------------------------------------------------------- the review
  const readyGroups = groups.filter((g) => info(g).readyToSave);
  const readyCount = readyGroups.reduce((n, g) => n + g.assertions.filter((a) => !a.saved).length, 0);
  const remainingOpen = tally.pending;
  const idx = groups.findIndex((g) => g.request_id === activeGroup);
  const nextOpen = groups.slice(idx + 1).find((g) => !info(g).saved && !info(g).readyToSave)
    || groups.slice(0, idx).find((g) => !info(g).saved && !info(g).readyToSave);

  return (
    <>
      <header className="page-head">
        <Link to={lastWorkspacePath()} className="back-link">Back to collections</Link>
        <h1>{isAudit ? "Review Saved Assertions" : "Review Assertions"}</h1>
        <p className="lede">
          {isAudit
            ? `These ${tally.total} assertions are already saved in ${data.run.collection_name}. Change only what needs fixing; everything else stays as it is.`
            : `${data.run.collection_name}, drafted ${data.run.started_at}`}
        </p>
      </header>

      <Progress stage={2} mode={data.run.mode} />

      {notice && <div className="notice notice-done" role="status">{notice}</div>}

      {isAudit ? (
        <section className="card review-summary" aria-label="Changes to saved assertions">
          <div className="summary-head">
            <div>
              <div className="summary-count">
                <strong>{tally.edit + tally.reject}</strong> {tally.edit + tally.reject === 1 ? "change" : "changes"}
              </div>
              <div className="muted small">
                {tally.edit + tally.reject
                  ? "Check your changes, then save them to Postman."
                  : "Nothing changed yet. Use Edit or Remove on any assertion that needs fixing."}
              </div>
            </div>
            <div className="summary-side">
              <span className={`autosave autosave-${progressState}`} role="status" aria-live="polite">
                {progressState === "saving" ? "Saving progress..."
                  : progressState === "saved" ? "Progress saved. You can leave and come back."
                  : progressState === "error" ? "Couldn't save progress. Check the API is running."
                  : "Progress is saved automatically."}
              </span>
              <span className="muted small">Shortcuts: A keep, E edit, R remove, J and K to move</span>
            </div>
          </div>
          <dl className="summary-stats">
            <div><dt>In Postman</dt><dd>{tally.total}</dd></div>
            <div><dt>Keeping As Is</dt><dd className="text-done">{tally.approve}</dd></div>
            <div><dt>Editing</dt><dd className="text-wait">{tally.edit}</dd></div>
            <div><dt>Removing</dt><dd className="text-error">{tally.reject}</dd></div>
          </dl>
        </section>
      ) : (
      <>
      <section className="card review-summary" aria-label="Review progress">
        <div className="summary-head">
          <div>
            <div className="summary-count"><strong>{tally.reviewed}</strong> of {tally.total} reviewed</div>
            <div className="muted small">
              {remainingOpen
                ? `${remainingOpen} still need a decision.${tally.saved ? ` ${tally.saved} are already saved in Postman.` : ""}`
                : readyCount ? "Every assertion has a decision. Save to Postman to finish." : "All done."}
            </div>
          </div>
          <div className="summary-side">
            <span className={`autosave autosave-${progressState}`} role="status" aria-live="polite">
              {progressState === "saving" ? "Saving progress..."
                : progressState === "saved" ? "Progress saved. You can leave and come back."
                : progressState === "error" ? "Couldn't save progress. Check the API is running."
                : "Progress is saved automatically."}
            </span>
            <span className="muted small">Shortcuts: A approve, E edit, R reject, J and K to move</span>
          </div>
        </div>
        <div className="meter" role="progressbar" aria-valuemin={0} aria-valuemax={tally.total}
             aria-valuenow={tally.reviewed} aria-label="Assertions reviewed">
          <span className="meter-approve" style={{ width: `${(tally.approve / tally.total) * 100}%` }} />
          <span className="meter-edit" style={{ width: `${(tally.edit / tally.total) * 100}%` }} />
          <span className="meter-reject" style={{ width: `${(tally.reject / tally.total) * 100}%` }} />
        </div>
        <dl className="summary-stats">
          <div><dt>Total</dt><dd>{tally.total}</dd></div>
          <div><dt>Approved</dt><dd className="text-done">{tally.approve}</dd></div>
          <div><dt>Edited</dt><dd className="text-wait">{tally.edit}</dd></div>
          <div><dt>Rejected</dt><dd className="text-error">{tally.reject}</dd></div>
          <div><dt>Not Reviewed</dt><dd>{tally.pending}</dd></div>
          <div><dt>Saved This Review</dt><dd className="text-done">{tally.saved}</dd></div>
        </dl>
      </section>
      </>
      )}

      <div className="split split-review">
        <nav className="card request-nav" aria-label="Requests in this review">
          {groups.map((g) => {
            const p = info(g);
            return (
              <button key={g.request_id} type="button"
                      className={`request-item ${g.request_id === activeGroup ? "is-on" : ""} ${p.saved ? "is-saved" : ""}`}
                      aria-pressed={g.request_id === activeGroup}
                      onClick={() => openGroup(g.request_id)}>
                <span className={`method ${METHOD_CLASS[g.method] || ""}`}>{g.method}</span>
                <span className="request-name">{g.name}</span>
                {p.saved
                  ? <span className="count count-saved">✓ Saved</span>
                  : isAudit
                    ? (() => {
                        const n = g.assertions.filter((x) => ["edit", "reject"].includes(decisions[x.index]?.action)).length;
                        return n ? <span className="count count-change">{n} {n === 1 ? "change" : "changes"}</span>
                                 : <span className="count">{g.assertions.length}</span>;
                      })()
                  : p.readyToSave
                    ? <span className="count count-done">Ready</span>
                    : <span className="count" aria-label={`${p.done} of ${p.total} reviewed`}>{p.done}/{p.total}</span>}
              </button>
            );
          })}
        </nav>

        <section className="cards" aria-label={`${group?.name} assertions`}>
          <div className="group-head">
            <h2 className="group-title">
              <span className={`method ${METHOD_CLASS[group?.method] || ""}`}>{group?.method}</span>{group?.name}
            </h2>
            {group && !groupSaved && !isAudit && openCards.some((a) => decisions[a.index]?.action === "pending") && (
              <button type="button" className="btn btn-sm" onClick={() => approveRemaining(group)}>
                Approve remaining {openCards.filter((a) => decisions[a.index]?.action === "pending").length}
              </button>
            )}
          </div>

          {groupSaved && (
            <div className="notice notice-done">
              Saved to Postman in this review. These are shown for reference; to change them later,
              use Review assertions on the collection.
            </div>
          )}

          {group?.assertions.map((a) => (a.saved ? (
            <AssertionCard key={a.index} assertion={a} saved />
          ) : (
            <AssertionCard key={a.index} assertion={a} decision={decisions[a.index]} audit={isAudit}
                           focused={openCards.indexOf(a) === focus}
                           ref={(el) => { cardRefs.current[a.index] = el; }}
                           onFocus={() => setFocus(openCards.indexOf(a))}
                           onChange={(d) => setDecision(a.index, d)} />
          )))}

          {group && isAudit && (() => {
            // Audit: nothing has to be decided, so always offer the next request in order
            const after = groups.slice(idx + 1).find((g) => !info(g).saved);
            return (
              <div className="next-request">
                <span className="muted small">
                  {after
                    ? `Done with ${group.name}? Anything you didn't change stays as it is.`
                    : "That's every request. Save your changes or close the review below."}
                </span>
                {after && (
                  <button type="button" className="btn btn-primary" onClick={() => openGroup(after.request_id)}>
                    Next: {after.method} {after.name}
                  </button>
                )}
              </div>
            );
          })()}

          {group && !isAudit && (groupSaved || info(group).readyToSave) && (
            <div className="next-request">
              <span className="muted small">
                {groupSaved ? `${group.name} is saved.` : `All assertions in ${group.name} have a decision.`}
              </span>
              {nextOpen ? (
                <button type="button" className="btn btn-primary" onClick={() => openGroup(nextOpen.request_id)}>
                  Next: {nextOpen.method} {nextOpen.name}
                </button>
              ) : (
                <span className="muted small">Nothing else to review. Save when you're ready.</span>
              )}
            </div>
          )}
        </section>
      </div>

      {error && <div className="notice notice-error" role="alert">{error}</div>}

      {isAudit ? (
        <div className="card save-bar">
          <div>
            <div className="strong">
              {tally.edit + tally.reject ? `${tally.edit + tally.reject} ${tally.edit + tally.reject === 1 ? "change" : "changes"} ready` : "No changes"}
            </div>
            <div className="muted small">
              {tally.edit + tally.reject
                ? `${tally.edit} ${tally.edit === 1 ? "edit" : "edits"} and ${tally.reject} ${tally.reject === 1 ? "removal" : "removals"} will be written to ${data.run.collection_name}. Everything else stays as it is. A backup is saved first.`
                : `Everything stays as it is in ${data.run.collection_name}.`}
            </div>
          </div>
          <div className="actions">
            {tally.edit + tally.reject ? (
              <>
                <button type="button" className="btn" onClick={discard} disabled={saving}>Discard changes</button>
                <button type="button" className="btn btn-primary btn-lg" onClick={save} disabled={saving}>
                  {saving ? "Saving to Postman..." : `Save ${tally.edit + tally.reject} ${tally.edit + tally.reject === 1 ? "change" : "changes"}`}
                </button>
              </>
            ) : (
              <button type="button" className="btn btn-primary btn-lg" onClick={closeWithoutChanges}>Close review</button>
            )}
          </div>
        </div>
      ) : (
      <>
      <div className="card save-bar">
        <div>
          <div className="strong">
            {readyCount
              ? `${readyGroups.length} ${readyGroups.length === 1 ? "request" : "requests"} ready to save`
              : remainingOpen ? `${tally.reviewed} of ${tally.total} reviewed` : "Review complete"}
          </div>
          <div className="muted small">
            {readyCount
              ? `${readyGroups.map((g) => g.name).join(", ")}: ${readyCount} decisions will be written to ${data.run.collection_name}${data.write_mode === "copy" ? " [QA APIPilot]" : ""}. A backup is saved first.`
              : "Finish every assertion in a request to save it. Nothing is written to Postman until you save."}
          </div>
        </div>
        <div className="actions">
          <button type="button" className="btn" onClick={discard} disabled={saving}>Discard review</button>
          <button type="button" className="btn btn-primary btn-lg" onClick={save} disabled={saving || readyCount === 0}>
            {saving ? "Saving to Postman..."
              : remainingOpen ? `Save ${readyGroups.length || ""} ${readyGroups.length === 1 ? "request" : "requests"}`.replace("  ", " ")
              : `Save to ${data.run.collection_name}`}
          </button>
        </div>
      </div>
      </>
      )}
    </>
  );
}

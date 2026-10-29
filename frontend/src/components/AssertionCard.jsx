import { forwardRef } from "react";

function confidenceTone(c) {
  if (c >= 0.9) return "done";
  if (c >= 0.7) return "waiting";
  return "error";
}

// Line-level diff: good enough to show what QA changed in a short pm.test script
function diffLines(before, after) {
  const a = before.split("\n");
  const b = after.split("\n");
  const inA = new Set(a.map((l) => l.trim()));
  const inB = new Set(b.map((l) => l.trim()));
  return {
    left: a.map((text) => ({ text, changed: !inB.has(text.trim()) })),
    right: b.map((text) => ({ text, changed: !inA.has(text.trim()) })),
  };
}

const ACTIONS = [
  { key: "approve", label: "Approve", hint: "A" },
  { key: "edit", label: "Edit", hint: "E" },
  { key: "reject", label: "Reject", hint: "R" },
];

const SAVED_LABEL = {
  approved: { text: "Approved", tone: "done" },
  edited: { text: "Edited", tone: "waiting" },
  rejected: { text: "Rejected, removed from Postman", tone: "error" },
};

const AUDIT_ACTIONS = [
  { key: "approve", label: "Keep", hint: "A" },
  { key: "edit", label: "Edit", hint: "E" },
  { key: "reject", label: "Remove", hint: "R" },
];
const AUDIT_NOTE = {
  approve: { text: "Stays as it is in Postman", cls: "note-keep" },
  edit: { text: "Will be updated in Postman", cls: "note-edit" },
  reject: { text: "Will be removed from Postman", cls: "note-remove" },
};

const AssertionCard = forwardRef(function AssertionCard({ assertion, decision, focused, onChange, onFocus, saved, audit }, ref) {
  const { index, description, source_rule, confidence, script } = assertion;

  if (saved) {
    const label = SAVED_LABEL[assertion.status] || { text: "Saved", tone: "neutral" };
    return (
      <article className={`card assertion is-saved is-${assertion.status}`}>
        <div className="assertion-head">
          <div>
            <div className="assertion-title">{description}</div>
            <div className="muted small">Rule: {source_rule}</div>
          </div>
          <span className={`pill pill-${label.tone}`}>{label.text}</span>
        </div>
        <pre className={`code-block ${assertion.status === "rejected" ? "is-dimmed" : ""}`}>{script}</pre>
        {assertion.reviewer_comment && <p className="muted small saved-reason">Reason: {assertion.reviewer_comment}</p>}
      </article>
    );
  }

  const edited = decision.script ?? script;
  const diff = decision.action === "edit" ? diffLines(script, edited) : null;

  return (
    <article ref={ref} className={`card assertion ${focused ? "is-focused" : ""} is-${decision.action}`}
             onClick={onFocus}>
      <div className="assertion-head">
        <div>
          <div className="assertion-title">
            {description}
            {decision.action === "pending" && <span className="not-reviewed">Not reviewed</span>}
            {audit && AUDIT_NOTE[decision.action] && (
              <span className={`audit-note ${AUDIT_NOTE[decision.action].cls}`}>{AUDIT_NOTE[decision.action].text}</span>
            )}
          </div>
          <div className="muted small">Rule: {source_rule}</div>
        </div>
        {assertion.origin === "saved" ? (
          <span className="pill pill-done">✓ Already in Postman</span>
        ) : (
          <span className={`pill pill-${confidenceTone(confidence)}`}>Confidence {confidence.toFixed(2)}</span>
        )}
      </div>

      {decision.action === "edit" ? (
        <>
          <label className="field-label" htmlFor={`script-${index}`}>Your edit</label>
          <textarea id={`script-${index}`} className="code-input" rows={6} value={edited}
                    onChange={(e) => onChange({ ...decision, script: e.target.value })} />
          <div className="diff">
            <div>
              <div className="field-label">Drafted by the agent</div>
              <div className="code-block">
                {diff.left.map((l, i) => (
                  <div key={i} className={`code-line ${l.changed ? "line-removed" : ""}`}>{l.text || " "}</div>
                ))}
              </div>
            </div>
            <div>
              <div className="field-label">After your edit</div>
              <div className="code-block">
                {diff.right.map((l, i) => (
                  <div key={i} className={`code-line ${l.changed ? "line-added" : ""}`}>{l.text || " "}</div>
                ))}
              </div>
            </div>
          </div>
        </>
      ) : (
        <pre className={`code-block ${decision.action === "reject" ? "is-dimmed" : ""}`}>{script}</pre>
      )}

      <div className="segmented" role="group" aria-label="Decision">
        {(audit ? AUDIT_ACTIONS : ACTIONS).map((a) => (
          <button key={a.key} type="button"
                  className={`seg seg-${a.key} ${decision.action === a.key ? "is-on" : ""}`}
                  aria-pressed={decision.action === a.key}
                  onClick={() => onChange({ ...decision, action: a.key })}>
            {a.label} <kbd>{a.hint}</kbd>
          </button>
        ))}
      </div>

      {(decision.action === "edit" || decision.action === "reject") && (
        <div className="field">
          <label className="field-label" htmlFor={`reason-${index}`}>
            Reason for {decision.action === "edit" ? "editing" : audit ? "removing" : "rejecting"}
          </label>
          <input id={`reason-${index}`} className="input" type="text" value={decision.comment || ""}
                 placeholder="e.g. hardcoded values, duplicate check, wrong rule"
                 onChange={(e) => onChange({ ...decision, comment: e.target.value })} />
        </div>
      )}
    </article>
  );
});

export default AssertionCard;

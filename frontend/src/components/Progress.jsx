import { STEPS, AVAILABLE_STEPS } from "../constants.js";

const Check = () => (
  <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
       strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"><path d="M5 12l5 5L20 7" /></svg>
);

// layout="row" for page headers, "list" for the narrow side panel.
// mode="audit" relabels step 2, because reviewing saved assertions doesn't draft anything.
export default function Progress({ stage, layout = "row", mode }) {
  const labels = STEPS.map((label, i) => (i === 1 && mode === "audit" ? "Load Saved Assertions" : label));
  return (
    <ol className={`stepper stepper-${layout}`} aria-label="Workflow progress">
      {labels.map((label, i) => {
        const soon = i >= AVAILABLE_STEPS;
        const state = soon ? "soon" : i < stage ? "done" : i === stage ? "current" : "todo";
        return (
          <li key={label} className={`st st-${state}`} aria-current={state === "current" ? "step" : undefined}>
            <span className="st-dot" aria-hidden="true">{state === "done" ? <Check /> : i + 1}</span>
            <span className="st-text">
              <span className="st-kicker">
                Step {i + 1}
                {state === "done" && <span className="sr-only"> (done)</span>}
                {state === "current" && <span className="st-now">You Are Here</span>}
              </span>
              <span className="st-label">{label}</span>
              {soon && <span className="soon-tag">Coming Soon</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

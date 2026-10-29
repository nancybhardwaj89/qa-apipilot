export const TAGLINE = "From Postman collection to Jira bug, with QA in control.";

export const STATUS = {
  not_tested: { label: "Not tested", tone: "neutral" },
  generating: { label: "Drafting assertions", tone: "waiting" },
  pending_review: { label: "Waiting for your review", tone: "waiting" },
  completed: { label: "Assertions saved", tone: "done" },
  failed: { label: "Run failed", tone: "error" },
  save_failed: { label: "Save failed, retry", tone: "error" },
  cancelled: { label: "Review discarded", tone: "neutral" },
};

export const STEPS = [
  "Pick a Collection",
  "Draft Assertions",
  "Review",
  "Save to Postman",
  "Run Tests",
  "Confirm Bugs in Jira",
];

// Steps after this one aren't built yet: shown as "coming soon", never as current
export const AVAILABLE_STEPS = 6;

// index of the step that is "current" for each run status
export const STAGE_BY_STATUS = {
  not_tested: 0,
  failed: 0,
  generating: 1,
  pending_review: 2,
  save_failed: 3,
  completed: 4,
};

export const statusInfo = (s) => STATUS[s] || STATUS.not_tested;
export const formatDate = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16).replace("T", " ");
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
};

// Remember the last opened workspace so "back" links and post-save redirects land there
const LAST_WS = "qa-apipilot:last-workspace";
export const rememberWorkspace = (id) => { try { sessionStorage.setItem(LAST_WS, id); } catch { /* ignore */ } };
export const lastWorkspacePath = () => {
  try { const id = sessionStorage.getItem(LAST_WS); return id ? `/workspaces/${id}` : "/"; } catch { return "/"; }
};

// Where a collection is in the workflow, including test runs
export const stageFor = (c) => {
  const base = STAGE_BY_STATUS[c.status] ?? 0;
  if (c.status === "completed" && c.last_test?.status === "passed") return 6;            // nothing to report
  if (c.status === "completed" && c.last_test?.triage_status === "done") return 6;
  if (c.status === "completed" && c.last_test && c.last_test.status !== "running") return 5;
  return base;
};
const LAST_ENV = "qa-apipilot:last-environment";
export const rememberEnvironment = (uid) => { try { localStorage.setItem(LAST_ENV, uid || ""); } catch { /* ignore */ } };
export const lastEnvironment = () => { try { return localStorage.getItem(LAST_ENV) || ""; } catch { return ""; } };

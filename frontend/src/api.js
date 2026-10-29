async function request(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    throw new Error(detail || `Request failed with status ${res.status}`);
  }
  return data;
}

export const api = {
  workspaces: () => request("/api/workspaces"),
  collections: (workspaceId) =>
    request(`/api/collections${workspaceId ? `?workspace=${encodeURIComponent(workspaceId)}` : ""}`),
  startRun: (collectionUid, workspaceId, mode = "draft") =>
    request("/api/runs", {
      method: "POST",
      body: JSON.stringify({ collection_uid: collectionUid, workspace_id: workspaceId, mode }),
    }),
  cancelRun: (threadId) => request(`/api/runs/${threadId}/cancel`, { method: "POST" }),
  runs: (status) => request(`/api/runs${status ? `?status=${status}` : ""}`),
  run: (threadId) => request(`/api/runs/${threadId}`),
  review: (threadId) => request(`/api/runs/${threadId}/review`),
  submitReview: (threadId, decisions) =>
    request(`/api/runs/${threadId}/review`, { method: "POST", body: JSON.stringify({ decisions }) }),
  saveDraft: (threadId, decisions) =>
    request(`/api/runs/${threadId}/draft`, { method: "PUT", body: JSON.stringify({ decisions }) }),
  retrySave: (threadId) => request(`/api/runs/${threadId}/retry-save`, { method: "POST" }),
  metrics: () => request("/api/metrics"),
  environments: () => request("/api/environments"),
  startTestRun: (collectionUid, workspaceId, environmentUid) =>
    request("/api/test-runs", {
      method: "POST",
      body: JSON.stringify({ collection_uid: collectionUid, workspace_id: workspaceId, environment_uid: environmentUid || null }),
    }),
  testRuns: (collectionUid) => request(`/api/test-runs${collectionUid ? `?collection_uid=${collectionUid}` : ""}`),
  testRun: (id) => request(`/api/test-runs/${id}`),
  startTriage: (id) => request(`/api/test-runs/${id}/triage`, { method: "POST" }),
  triage: (id) => request(`/api/test-runs/${id}/triage`),
  linkBug: (id, index, story) =>
    request(`/api/test-runs/${id}/bugs/${index}/link`, { method: "POST", body: JSON.stringify({ story }) }),
  confirmBugs: (id, decisions) =>
    request(`/api/test-runs/${id}/triage/confirm`, { method: "POST", body: JSON.stringify({ decisions }) }),
};

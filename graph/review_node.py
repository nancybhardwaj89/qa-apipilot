from langgraph.types import interrupt


def review_node(state):
    """Gate 1: pause the graph so QA can approve, edit, or reject each assertion.

    Resume value format (sent via Command(resume=...)):
        {"0": {"action": "approve"},
         "1": {"action": "edit", "script": "pm.test(...)", "comment": "why"},
         "2": {"action": "reject", "comment": "why"}}
    Assertions with no decision stay "proposed" and are never written to Postman.
    """
    items = [
        {
            "index": i,
            "request_id": a.request_id,
            "description": a.description,
            "script": a.script,
            "source_rule": a.source_rule,
            "confidence": a.confidence,
            "origin": getattr(a, "origin", "drafted"),
        }
        for i, a in enumerate(state["assertions"])
        if a.status == "proposed"          # decided earlier in this run (partial save): don't ask again
    ]

    decisions = interrupt({"gate": "assertion_review", "assertions": items})

    updated = []
    for i, a in enumerate(state["assertions"]):
        a = a.model_copy()
        d = decisions.get(str(i))
        if d and a.status == "proposed":
            if d["action"] == "approve":
                a.status = "approved"
            elif d["action"] == "edit":
                a.status = "edited"
                a.script = d["script"]
            elif d["action"] == "reject":
                a.status = "rejected"
            a.reviewer_comment = d.get("comment")
        updated.append(a)

    return {"assertions": updated}

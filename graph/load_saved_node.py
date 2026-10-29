import re

from graph.state import Assertion
from graph.writeback_node import START, END, _walk

TEST_START = re.compile(r"^\s*pm\.test\(")
TITLE = re.compile(r"pm\.test\(\s*([\"'`])(.*?)\1")
RULE = re.compile(r"^\s*//\s*rule:\s*(.*)$")


def _saved_block(lines):
    """Lines between the QA APIPilot start and end markers (end optional for older saves)."""
    if START not in lines:
        return []
    i = lines.index(START) + 1
    j = lines.index(END, i) if END in lines[i:] else len(lines)
    return lines[i:j]


def _split_tests(block):
    """Split a saved block into (script, rule) pairs, one per pm.test(...)."""
    tests, current, rule, pending_rule = [], [], None, None
    for line in block:
        m = RULE.match(line)
        if m:
            if current:
                tests.append((current, rule))
                current = []
            pending_rule = m.group(1).strip()
            continue
        if TEST_START.match(line):
            if current:
                tests.append((current, rule))
            current, rule, pending_rule = [line], pending_rule, None
        elif current:
            current.append(line)
    if current:
        tests.append((current, rule))
    return [("\n".join(c).strip(), r) for c, r in tests]


def load_saved_node(state):
    """Audit mode: load the assertions already saved in Postman instead of drafting new ones."""
    out = []
    for item in _walk(state["collection"]["item"]):
        event = next((e for e in item.get("event", []) if e.get("listen") == "test"), None)
        if not event:
            continue
        lines = event["script"].get("exec", [])
        if isinstance(lines, str):
            lines = lines.splitlines()
        for script, rule in _split_tests(_saved_block(lines)):
            title = TITLE.search(script)
            out.append(Assertion(
                request_id=item["id"],
                description=title.group(2) if title else "Saved assertion",
                script=script,
                source_rule=rule or "Saved earlier (rule not recorded)",
                confidence=1.0,
                origin="saved",
            ))
    return {"assertions": out}

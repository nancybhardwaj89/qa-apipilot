import os
import uuid
from dotenv import load_dotenv

load_dotenv()  # must run before importing the graph (Groq client reads env at import)

from langgraph.types import Command
from graph.build_graph import build_graph

graph = build_graph()
config = {"configurable": {"thread_id": str(uuid.uuid4())}}
print("Thread:", config["configurable"]["thread_id"])

# 1. Run until the graph pauses at Gate 1
result = graph.invoke({"collection_uid": os.getenv("COLLECTION_UID")}, config)
payload = result["__interrupt__"][0].value

# 2. QA reviews each assertion in the terminal
decisions = {}
for a in payload["assertions"]:
    print(f"\n#{a['index']} [{a['confidence']}] {a['description']}")
    print(f"   rule: {a['source_rule']}")
    print(f"   {a['script']}")
    choice = input("   [a]pprove / [e]dit / [r]eject (default a): ").strip().lower() or "a"

    if choice == "e":
        new_script = input("   new script (one line): ").strip()
        comment = input("   reason: ").strip()
        decisions[str(a["index"])] = {"action": "edit", "script": new_script, "comment": comment}
    elif choice == "r":
        comment = input("   reason: ").strip()
        decisions[str(a["index"])] = {"action": "reject", "comment": comment}
    else:
        decisions[str(a["index"])] = {"action": "approve"}

# 3. Resume the graph with QA's decisions
final = graph.invoke(Command(resume=decisions), config)

counts = {}
for a in final["assertions"]:
    counts[a.status] = counts.get(a.status, 0) + 1
print("\nGate 1 complete:", counts)
print("Working copy:", final.get("working_copy_uid"))
print("Write-back:", final.get("writeback_summary"))
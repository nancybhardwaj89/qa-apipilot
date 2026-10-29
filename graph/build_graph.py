import sqlite3
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from graph.state import APIPilotState
from graph.load_node import load_node
from graph.parse_node import parse_node
from graph.generate_node import generate_node
from graph.load_saved_node import load_saved_node
from graph.review_node import review_node
from graph.writeback_node import writeback_node


def build_graph(db_path: str = "apipilot.db"):
    g = StateGraph(APIPilotState)

    g.add_node("load", load_node)
    g.add_node("parse", parse_node)
    g.add_node("generate", generate_node)
    g.add_node("load_saved", load_saved_node)
    g.add_node("review", review_node)
    g.add_node("writeback", writeback_node)

    g.add_edge(START, "load")
    g.add_edge("load", "parse")
    # draft mode: the LLM drafts new assertions; audit mode: review what is already saved in Postman
    g.add_conditional_edges("parse", lambda s: "load_saved" if s.get("mode") == "audit" else "generate",
                            {"load_saved": "load_saved", "generate": "generate"})
    g.add_edge("generate", "review")
    g.add_edge("load_saved", "review")
    g.add_edge("review", "writeback")
    # Partial save: some assertions still undecided -> back to review (the run stays open)
    g.add_conditional_edges(
        "writeback",
        lambda s: "review" if any(a.status == "proposed" for a in s["assertions"]) else END,
        {"review": "review", END: END},
    )

    serde = JsonPlusSerializer(allowed_msgpack_modules=[
        ("graph.state", "Assertion"),
        ("graph.state", "Verdict"),
    ])
    conn = sqlite3.connect(db_path, check_same_thread=False)
    return g.compile(checkpointer=SqliteSaver(conn, serde=serde))

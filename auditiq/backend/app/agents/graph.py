"""
LangGraph StateGraph assembly. This is the only file that wires nodes
together — node logic itself lives in the individual *_node.py modules.
"""
from langgraph.graph import END, StateGraph

from app.agents.data_fetch_node import data_fetch_node
from app.agents.interview_node import interview_node
from app.agents.peer_discovery_node import peer_discovery_node
from app.agents.profile_builder_node import profile_builder_node
from app.agents.report_writer_node import report_writer_node
from app.agents.state import ValuationState
from app.agents.valuation_node import valuation_node


def route_after_profile(state: ValuationState) -> str:
    if state["missing_fields"]:
        return "needs_more_info"
    return "ready"


def build_graph():
    g = StateGraph(ValuationState)

    g.add_node("interview", interview_node)
    g.add_node("build_profile", profile_builder_node)
    g.add_node("fetch_data", data_fetch_node)
    g.add_node("find_peers", peer_discovery_node)
    g.add_node("value", valuation_node)
    g.add_node("write_report", report_writer_node)

    g.set_entry_point("interview")
    g.add_edge("interview", "build_profile")

    g.add_conditional_edges(
        "build_profile",
        route_after_profile,
        {
            # NOTE: deliberately ends the turn here rather than looping back
            # to "interview" within the same invocation. Looping back inside
            # a single ainvoke() would re-ask the same question forever
            # since no new user message arrives mid-graph-run. The chat
            # route persists state and waits for the next user turn, which
            # re-enters at "interview" with the new message already present.
            "needs_more_info": END,
            "ready": "fetch_data",
        },
    )

    g.add_edge("fetch_data", "find_peers")
    g.add_edge("find_peers", "value")
    g.add_edge("value", "write_report")
    g.add_edge("write_report", END)

    return g.compile()

"""
Valuation node: thin wrapper around services.valuation. All arithmetic
lives in that deterministic module — this node only handles control flow
and error capture. The LLM never sees raw multiples until report_writer.
"""
from app.agents.state import ValuationState
from app.services.forensic_flags import run_all_flags
from app.services.valuation import compute_valuation


async def valuation_node(state: ValuationState) -> ValuationState:
    profile = state["profile"]
    peers = state["selected_peers"]

    if profile is None:
        state["error_log"].append("valuation_node_called_without_profile")
        return state

    try:
        state["valuation_result"] = compute_valuation(
            profile=profile,
            peers=peers,
            anchors=state["anchor_companies"],
            universe_size=state["universe_size"],
        )
    except ValueError as e:
        state["error_log"].append(f"valuation_failed: {e}")
        state["valuation_result"] = None

    state["forensic_flags"] = run_all_flags(
        profile=profile,
        instafinancials_data=state.get("instafinancials_data"),
        gst_result={"verified": state.get("gst_verified"), "flags": state.get("gst_flags", [])},
        tofler_data=state.get("tofler_data"),
        scraped_website=state.get("scraped_website"),
        peers=peers,
    )

    state["current_stage"] = "report"
    return state

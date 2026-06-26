"""
Peer discovery node: thin wrapper around services.peer_discovery that
slots the result into graph state. All scoring/ranking logic itself lives
in the service layer (deterministic, independently unit-tested).
"""
from app.agents.state import ValuationState
from app.services.peer_discovery import run_peer_discovery


async def peer_discovery_node(state: ValuationState) -> ValuationState:
    profile = state["profile"]
    if profile is None:
        state["error_log"].append("peer_discovery_node_called_without_profile")
        return state

    website_context = ""
    if state.get("scraped_website"):
        website_context = " ".join(v for v in state["scraped_website"].values() if v)

    try:
        anchors, universe, top5 = await run_peer_discovery(
            profile, website_context, error_log=state["error_log"]
        )
    except Exception as e:
        state["error_log"].append(f"peer_discovery_failed: {e}")
        anchors, universe, top5 = [], [], []

    state["anchor_companies"] = anchors
    state["candidate_universe"] = universe
    state["universe_size"] = len(universe)
    state["selected_peers"] = top5
    state["current_stage"] = "value"
    return state

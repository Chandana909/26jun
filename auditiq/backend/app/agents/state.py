"""
LangGraph state definition. This TypedDict is the single object threaded
through every node in the graph and persisted (as JSON) in Redis between
chat turns.
"""
from typing import Annotated, Optional, TypedDict

from langgraph.graph.message import add_messages

from app.models import CompanyProfile, ForensicFlag, PeerData, ValuationResult


class ValuationState(TypedDict):
    # Conversation
    messages: Annotated[list, add_messages]
    session_id: str
    current_stage: str  # interview | validate | fetch | peers | value | report | done

    # Profile building
    raw_fields: dict
    missing_fields: list[str]
    profile: Optional[CompanyProfile]

    # Data fetch results
    instafinancials_data: Optional[dict]
    tofler_data: Optional[dict]
    gst_verified: bool
    gst_flags: list[str]
    scraped_website: Optional[dict]
    scraped_google: Optional[list[str]]

    # Peer discovery
    anchor_companies: list[str]
    candidate_universe: list[str]
    universe_size: int
    peer_candidates: list[PeerData]
    selected_peers: list[PeerData]

    # Valuation
    valuation_result: Optional[ValuationResult]
    forensic_flags: list[ForensicFlag]

    # Output
    report_narrative: Optional[str]
    report_pdf_path: Optional[str]
    error_log: list[str]


REQUIRED_FIELDS = ["company_name", "sector", "revenue_cr", "ebitda_cr", "total_debt_cr", "city"]


def new_initial_state(session_id: str) -> ValuationState:
    """Single source of truth for a brand-new session's state shape."""
    return ValuationState(
        messages=[],
        session_id=session_id,
        current_stage="interview",
        raw_fields={},
        missing_fields=list(REQUIRED_FIELDS),
        profile=None,
        instafinancials_data=None,
        tofler_data=None,
        gst_verified=False,
        gst_flags=[],
        scraped_website=None,
        scraped_google=None,
        anchor_companies=[],
        candidate_universe=[],
        universe_size=0,
        peer_candidates=[],
        selected_peers=[],
        valuation_result=None,
        forensic_flags=[],
        report_narrative=None,
        report_pdf_path=None,
        error_log=[],
    )


# ── JSON <-> ValuationState boundary helpers ────────────────────────────────
#
# LangGraph's `add_messages` reducer converts plain {"role","content"} dicts
# into LangChain BaseMessage objects as soon as a graph run starts. Those
# objects are not JSON-serializable, so anything crossing the Redis
# persistence boundary must be normalized in both directions. Pydantic
# model fields (profile, peers, valuation_result, forensic_flags) face the
# same problem and are handled the same way: model_dump() going out,
# model_validate()/constructor going in.

def messages_to_plain_dicts(messages: list) -> list[dict]:
    """Normalize a list that may contain LangChain BaseMessage objects
    and/or plain {"role","content"} dicts into a uniform list of plain
    dicts, suitable for JSON persistence and for feeding back into the
    graph on the next turn."""
    normalized: list[dict] = []
    for m in messages:
        if isinstance(m, dict):
            role = m.get("role") or m.get("type") or "user"
            normalized.append({"role": role, "content": m.get("content", "")})
        else:
            mtype = getattr(m, "type", "user")
            role = {"human": "user", "ai": "assistant"}.get(mtype, mtype)
            normalized.append({"role": role, "content": getattr(m, "content", "")})
    return normalized


def serialize_state(state: "ValuationState") -> dict:
    """Produce a plain-JSON-safe dict from a live ValuationState."""
    from app.models import CompanyProfile, ForensicFlag, PeerData, ValuationResult  # noqa: F401

    out = dict(state)
    out["messages"] = messages_to_plain_dicts(state.get("messages") or [])

    profile = state.get("profile")
    out["profile"] = profile.model_dump(mode="json") if profile else None

    valuation = state.get("valuation_result")
    out["valuation_result"] = valuation.model_dump(mode="json") if valuation else None

    out["peer_candidates"] = [p.model_dump(mode="json") for p in state.get("peer_candidates") or []]
    out["selected_peers"] = [p.model_dump(mode="json") for p in state.get("selected_peers") or []]
    out["forensic_flags"] = [f.model_dump(mode="json") for f in state.get("forensic_flags") or []]

    return out


def deserialize_state(data: dict) -> "ValuationState":
    """Reconstruct a live ValuationState (with real Pydantic objects) from
    the plain dict loaded back out of Redis."""
    from app.models import CompanyProfile, ForensicFlag, PeerData, ValuationResult

    state = dict(data)

    state["profile"] = CompanyProfile(**data["profile"]) if data.get("profile") else None
    state["valuation_result"] = (
        ValuationResult(**data["valuation_result"]) if data.get("valuation_result") else None
    )
    state["peer_candidates"] = [PeerData(**p) for p in data.get("peer_candidates") or []]
    state["selected_peers"] = [PeerData(**p) for p in data.get("selected_peers") or []]
    state["forensic_flags"] = [ForensicFlag(**f) for f in data.get("forensic_flags") or []]
    # messages are kept as plain {"role","content"} dicts — valid input for
    # the add_messages reducer on the next graph.ainvoke() call.

    return state  # type: ignore[return-value]

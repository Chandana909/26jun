"""
Report writer node: the LLM narrates the already-computed numbers into a
markdown report. It is explicitly instructed not to recompute anything,
and this node never lets the narrative overwrite the deterministic
ValuationResult / ForensicFlag objects already in state.
"""
import json

from app.agents.llm_client import chat
from app.agents.prompts import REPORT_NARRATION_SYSTEM
from app.agents.state import ValuationState


async def report_writer_node(state: ValuationState) -> ValuationState:
    profile = state["profile"]
    valuation = state["valuation_result"]

    if profile is None or valuation is None:
        state["error_log"].append("report_writer_node_missing_inputs")
        state["report_narrative"] = (
            "## Valuation Unavailable\n\n"
            "We could not compute a valuation for this company — insufficient peer "
            "data was found. Please review the error log for details."
        )
        state["current_stage"] = "done"
        return {**state, "messages": [{"role": "assistant", "content": state["report_narrative"]}]}

    peers = state["selected_peers"]
    flags = state["forensic_flags"]

    system = REPORT_NARRATION_SYSTEM.format(
        profile_json=profile.model_dump_json(indent=2),
        peers_json=json.dumps([p.model_dump() for p in peers], indent=2, default=str),
        valuation_json=valuation.model_dump_json(indent=2),
        flags_json=json.dumps([f.model_dump() for f in flags], indent=2),
        anchors=", ".join(state["anchor_companies"]) or "none",
        universe_size=state["universe_size"],
    )

    try:
        narrative = await chat(
            system=system,
            messages=[{"role": "user", "content": "Write the report now."}],
            max_tokens=4096,
            temperature=0.3,
        )
    except Exception as e:
        state["error_log"].append(f"report_narration_failed: {e}")
        narrative = _fallback_narrative(profile, valuation, flags)

    state["report_narrative"] = narrative
    state["current_stage"] = "done"

    return {**state, "messages": [{"role": "assistant", "content": "Your valuation report is ready."}]}


def _fallback_narrative(profile, valuation, flags) -> str:
    triggered = [f for f in flags if f.triggered]
    lines = [
        f"## Valuation Summary for {profile.company_name}",
        "",
        f"Estimated equity value: ₹{valuation.equity_value_low_cr}Cr - "
        f"₹{valuation.equity_value_mid_cr}Cr - ₹{valuation.equity_value_high_cr}Cr "
        f"(low-mid-high), via {valuation.primary_method}.",
        "",
        f"Private company discount applied: {int(valuation.private_discount_applied * 100)}%.",
        "",
        "## Forensic Integrity Flags",
        "",
    ]
    if triggered:
        for f in triggered:
            lines.append(f"- **{f.flag_id} {f.name}** ({f.severity}): {f.detail}")
    else:
        lines.append("No flags were triggered.")
    lines += [
        "",
        "## Limitations & Caveats",
        "",
        "This is an indicative valuation only, generated automatically, and is not a "
        "substitute for full financial and legal due diligence.",
    ]
    return "\n".join(lines)

"""
Interview node: drives the natural-language conversation with the founder.
Pure LLM conversation — no extraction, no math. Extraction happens in
profile_builder_node.

IMPORTANT: state["messages"] uses the LangGraph `add_messages` reducer, so
by the time this node runs, entries may already be LangChain BaseMessage
objects rather than plain dicts. We normalize on read via
messages_to_plain_dicts, and on write we return ONLY the new message(s) as
the increment for the reducer to append — never the full accumulated list,
or it would be re-appended and duplicated.
"""
from app.agents.llm_client import chat
from app.agents.prompts import INTERVIEW_SYSTEM
from app.agents.state import ValuationState, messages_to_plain_dicts


async def interview_node(state: ValuationState) -> ValuationState:
    messages = messages_to_plain_dicts(state["messages"])

    if not messages:
        opening = (
            "Hi, I'm Deloitte's valuation analyst. To get started, tell me a bit "
            "about your business: company name, sector, city, and your most recent "
            "year's revenue, EBITDA, and total debt (in Crore INR)."
        )
        return {**state, "messages": [{"role": "assistant", "content": opening}]}

    system = INTERVIEW_SYSTEM.format(
        missing_fields=state["missing_fields"],
        current_profile=state["raw_fields"],
    )

    try:
        llm_messages = [m for m in messages if m["role"] in ("user", "assistant")]
        reply = await chat(system=system, messages=llm_messages, max_tokens=512, temperature=0.3)
    except Exception as e:
        state["error_log"].append(f"interview_node_llm_failed: {e}")
        reply = (
            "Sorry, I had trouble processing that — could you repeat your last answer? "
            f"Still need: {', '.join(state['missing_fields'])}."
        )

    return {**state, "messages": [{"role": "assistant", "content": reply}]}

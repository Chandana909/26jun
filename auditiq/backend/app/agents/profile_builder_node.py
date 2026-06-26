"""
Profile builder node: turns the raw conversation (plus any scraped website
text) into a structured CompanyProfile via LLM extraction, then validates
it deterministically. The LLM only extracts fields it is confident about —
it never invents numbers. Missing required fields route back to interview.
"""
import json
import re

from app.agents.llm_client import chat
from app.agents.prompts import EXTRACTION_SYSTEM
from app.agents.state import REQUIRED_FIELDS, ValuationState, messages_to_plain_dicts
from app.models import CompanyProfile


async def profile_builder_node(state: ValuationState) -> ValuationState:
    messages = messages_to_plain_dicts(state["messages"])
    conversation = "\n".join(f"{m['role']}: {m['content']}" for m in messages)

    website_text = ""
    if state.get("scraped_website"):
        website_text = " ".join(v for v in state["scraped_website"].values() if v)

    system = EXTRACTION_SYSTEM.format(conversation=conversation, website_text=website_text[:2000])

    try:
        raw = await chat(
            system=system,
            messages=[{"role": "user", "content": "Extract the fields now."}],
            max_tokens=1024,
            temperature=0.0,
        )
        extracted = _safe_json_parse(raw)
    except Exception as e:
        state["error_log"].append(f"profile_extraction_failed: {e}")
        extracted = {}

    merged = dict(state["raw_fields"])
    for k, v in extracted.items():
        if v is not None:
            merged[k] = v
    state["raw_fields"] = merged

    missing = [f for f in REQUIRED_FIELDS if not merged.get(f) and merged.get(f) != 0]
    state["missing_fields"] = missing

    if not missing:
        try:
            state["profile"] = CompanyProfile(**_coerce_profile_fields(merged))
            state["current_stage"] = "fetch"
        except Exception as e:
            state["error_log"].append(f"profile_validation_failed: {e}")
            state["missing_fields"] = REQUIRED_FIELDS
            state["current_stage"] = "interview"
    else:
        state["current_stage"] = "interview"

    return state


def _safe_json_parse(raw: str) -> dict:
    cleaned = re.sub(r"^```(json)?|```$", "", raw.strip(), flags=re.MULTILINE).strip()
    try:
        data = json.loads(cleaned)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _coerce_profile_fields(raw: dict) -> dict:
    allowed = set(CompanyProfile.model_fields.keys())
    return {k: v for k, v in raw.items() if k in allowed}

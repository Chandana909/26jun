"""
POST /api/chat   — advance the conversation / valuation graph by one turn.
GET  /api/report/{session_id} — fetch the finished ValuationReport, if ready.
GET  /api/report/{session_id}/pdf — download the generated PDF for that report.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.agents.graph import build_graph
from app.agents.state import messages_to_plain_dicts
from app.models import ChatRequest, ChatResponse, ValuationReport
from app.services.pdf_report import generate_pdf
from app.session_store import session_store

router = APIRouter(prefix="/api")
_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


@router.post("/chat", response_model=ChatResponse)
async def chat_endpoint(req: ChatRequest):
    state = await session_store.load(req.session_id)
    if not state:
        raise HTTPException(404, "Session not found")

    state["messages"] = state["messages"] + [{"role": "user", "content": req.message}]

    graph = get_graph()
    try:
        result = await graph.ainvoke(state)
    except Exception as e:
        # The graph itself should never raise (every node fails soft into
        # error_log) but we guard the boundary anyway rather than 500 with
        # no context for the user.
        state["error_log"].append(f"graph_invocation_failed: {e}")
        await session_store.save(req.session_id, state)
        raise HTTPException(500, f"Something went wrong processing your message: {e}")

    await session_store.save(req.session_id, result)

    plain_messages = messages_to_plain_dicts(result["messages"])
    assistant_messages = [m for m in plain_messages if m["role"] == "assistant"]
    reply = assistant_messages[-1]["content"] if assistant_messages else ""

    report = _build_report(result) if result["current_stage"] == "done" else None

    return ChatResponse(
        session_id=req.session_id,
        reply=reply,
        stage=result["current_stage"],
        profile_complete=result["profile"] is not None,
        report=report,
    )


@router.get("/report/{session_id}", response_model=ValuationReport)
async def get_report(session_id: str):
    state = await session_store.load(session_id)
    if not state:
        raise HTTPException(404, "Session not found")
    if state["current_stage"] != "done" or not state.get("valuation_result"):
        raise HTTPException(409, "Report is not ready yet for this session")

    report = _build_report(state)
    if not report.pdf_path:
        pdf_path = generate_pdf(report)
        if pdf_path:
            report.pdf_path = pdf_path
            state["report_pdf_path"] = pdf_path
            await session_store.save(session_id, state)
    return report


@router.get("/report/{session_id}/pdf")
async def get_report_pdf(session_id: str):
    state = await session_store.load(session_id)
    if not state:
        raise HTTPException(404, "Session not found")
    if state["current_stage"] != "done" or not state.get("valuation_result"):
        raise HTTPException(409, "Report is not ready yet for this session")

    pdf_path = state.get("report_pdf_path")
    if not pdf_path:
        report = _build_report(state)
        pdf_path = generate_pdf(report)
        if pdf_path:
            state["report_pdf_path"] = pdf_path
            await session_store.save(session_id, state)

    if not pdf_path:
        raise HTTPException(500, "PDF generation failed for this report")

    company = state["profile"].company_name if state.get("profile") else "report"
    safe_name = "".join(c for c in company if c.isalnum() or c in (" ", "_", "-")).strip() or "report"
    return FileResponse(pdf_path, media_type="application/pdf", filename=f"Deloitte_{safe_name}.pdf")


def _build_report(state: dict) -> ValuationReport:
    profile = state["profile"]
    valuation = state["valuation_result"]
    return ValuationReport(
        session_id=state["session_id"],
        company_name=profile.company_name if profile else "Unknown",
        profile=profile,
        peers=state.get("selected_peers", []),
        valuation=valuation,
        forensic_flags=state.get("forensic_flags", []),
        narrative=state.get("report_narrative") or "",
        pdf_path=state.get("report_pdf_path"),
        generated_at=datetime.now(timezone.utc).isoformat(),
    )

"""
POST /api/session — create a brand-new valuation session.
"""
import uuid

from fastapi import APIRouter

from app.agents.state import new_initial_state
from app.session_store import session_store

router = APIRouter(prefix="/api")


@router.post("/session")
async def create_session():
    session_id = str(uuid.uuid4())
    initial_state = new_initial_state(session_id)
    await session_store.save(session_id, initial_state)
    return {"session_id": session_id}

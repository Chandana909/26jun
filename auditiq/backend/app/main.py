"""
FastAPI application entrypoint: CORS, lifespan (graph warm-up), router
registration, and static serving of the pre-built frontend bundle.
"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.routes import chat, session


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: warm up graph compilation so the first real request isn't slow.
    from app.agents.graph import build_graph

    build_graph()
    yield
    # Shutdown: nothing to clean up — Redis client closes with the process.


app = FastAPI(title="Deloitte Valuation Platform", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Tighten in production.
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(session.router)
app.include_router(chat.router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


# Serve the pre-built frontend if it exists (mounted last so /api/* above
# takes precedence over the catch-all static route).
dist = Path(__file__).parent.parent.parent / "frontend" / "dist"
if dist.exists():
    app.mount("/", StaticFiles(directory=str(dist), html=True), name="frontend")

"""
AI Co-Worker Engine - FastAPI Application
Edtronaut Take-Home Assignment

This engine powers AI NPCs (Non-Player Characters) in workplace simulations.
Each co-worker has personality, memory, goals, and can use tools.

Data persisted in MongoDB.
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from contextlib import asynccontextmanager
import os
from dotenv import load_dotenv

# Load .env from project root
load_dotenv()

# Set model name globally if specified
MODEL_NAME = os.getenv("MODEL_NAME", "gpt-4o-mini")

from app.models.schemas import (
    ChatRequest,
    ChatResponse,
    SimulationConfig,
    CoWorkerStatus,
    SessionResetRequest,
)
from app.core.orchestrator import Orchestrator
from app.core.session import SessionManager
from app.db.database import db


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize services on startup."""
    print("🚀 AI Co-Worker Engine starting...")

    # Connect to MongoDB
    await db.connect()

    app.state.session_manager = SessionManager()
    app.state.orchestrator = Orchestrator()
    yield

    # Disconnect MongoDB
    await db.disconnect()
    print("👋 AI Co-Worker Engine shutting down...")


app = FastAPI(
    title="AI Co-Worker Engine",
    description="NPC Engine for workplace simulations — powers AI co-workers with personality, memory, and goals.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files (frontend)
STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
if os.path.exists(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def root():
    """Serve the frontend UI."""
    index_path = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {
        "service": "AI Co-Worker Engine",
        "version": "1.0.0",
        "status": "running",
        "description": "NPC engine for workplace simulations",
    }


@app.get("/health")
async def health():
    return {"status": "healthy", "database": "mongodb"}


@app.post("/simulation/init")
async def init_simulation(config: SimulationConfig):
    """Initialize a new simulation with selected co-workers."""
    orchestrator: Orchestrator = app.state.orchestrator
    session_mgr: SessionManager = app.state.session_manager
    from app.agents.registry import get_co_workers_for_simulation

    available_ids = {
        co_worker["id"] for co_worker in get_co_workers_for_simulation(config.simulation_id)
    }
    invalid_ids = [
        co_worker_id for co_worker_id in config.active_co_workers
        if co_worker_id not in available_ids
    ]
    if invalid_ids:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown co-workers for simulation '{config.simulation_id}': {', '.join(invalid_ids)}",
        )

    session = session_mgr.create_session(config.simulation_id, config.active_co_workers)
    orchestrator.load_co_workers(
        session,
        config.simulation_id,
        active_co_workers=config.active_co_workers,
    )

    # Save session to MongoDB
    await db.create_session(
        session_id=session.session_id,
        simulation_id=config.simulation_id,
        active_co_workers=config.active_co_workers,
    )

    # Save initial checkpoint states
    from app.agents.registry import get_checkpoints_for_simulation
    checkpoints = get_checkpoints_for_simulation(config.simulation_id)
    for cp in checkpoints:
        await db.save_checkpoint(
            session_id=session.session_id,
            checkpoint_id=cp.checkpoint_id,
            description=cp.description,
            module=cp.module,
        )

    return {
        "session_id": session.session_id,
        "active_co_workers": config.active_co_workers,
        "simulation_id": config.simulation_id,
        "status": "initialized",
    }


@app.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """
    Send a message in the simulation.
    The orchestrator routes to the appropriate co-worker(s),
    runs the supervisor check, and returns responses.
    """
    orchestrator: Orchestrator = app.state.orchestrator
    session_mgr: SessionManager = app.state.session_manager

    session = session_mgr.get_session(request.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    # Process message through orchestrator
    response = await orchestrator.process_turn(
        session=session,
        user_message=request.message,
        target_co_worker=request.target_co_worker,
    )

    # ─── Persist to MongoDB ────────────────────────────────────

    # Save user message
    await db.save_turn(
        session_id=session.session_id,
        turn=session.turn_count - 1,  # user turn
        speaker="user",
        role="Simulation Taker",
        content=request.message,
    )

    # Save co-worker responses
    for resp in response.co_worker_responses:
        await db.save_turn(
            session_id=session.session_id,
            turn=session.turn_count,
            speaker=resp.co_worker_name,
            role=resp.co_worker_role,
            content=resp.message,
            mood=resp.mood.value,
        )

        # Update co-worker state in MongoDB
        cw_id = _find_coworker_id(session, resp.co_worker_name)
        if cw_id and cw_id in session.co_workers:
            cw = session.co_workers[cw_id]
            await db.save_coworker_state(
                session_id=session.session_id,
                coworker_id=cw_id,
                name=cw.name,
                role=cw.role,
                state=cw.get_personality_state(),
            )

    # Save supervisor action
    if response.supervisor_action:
        await db.save_supervisor_action(
            session_id=session.session_id,
            turn=session.turn_count,
            action={
                "triggered": response.supervisor_action.triggered,
                "action": response.supervisor_action.action,
                "message": response.supervisor_action.message,
                "reason": response.supervisor_action.reason,
            },
        )

    # Save updated checkpoint progress
    if session.supervisor:
        for checkpoint in session.supervisor.checkpoints:
            await db.save_checkpoint(
                session_id=session.session_id,
                checkpoint_id=checkpoint.checkpoint_id,
                description=checkpoint.description,
                module=checkpoint.module,
                achieved=checkpoint.achieved,
                evidence=checkpoint.evidence,
            )

    # Update session turn count
    await db.update_session_turn(session.session_id, session.turn_count)

    return response


@app.get("/session/{session_id}/status")
async def session_status(session_id: str):
    """Get current session state — from memory + MongoDB."""
    session_mgr: SessionManager = app.state.session_manager
    session = session_mgr.get_session(session_id)

    if not session:
        # Try MongoDB for historical session
        mongo_session = await db.get_session(session_id)
        if mongo_session:
            coworker_states = await db.get_coworker_states(session_id)
            return {
                "session_id": session_id,
                "simulation_id": mongo_session["simulation_id"],
                "turn_count": mongo_session["turn_count"],
                "status": mongo_session["status"],
                "co_workers": {s["name"]: {"personality_state": {
                    "mood": s["mood"], "trust": s["trust"],
                    "respect": s["respect"], "annoyance": s["annoyance"],
                }} for s in coworker_states},
                "source": "mongodb",
            }
        raise HTTPException(status_code=404, detail="Session not found")

    return {
        "session_id": session.session_id,
        "simulation_id": session.simulation_id,
        "turn_count": session.turn_count,
        "co_workers": {
            name: {
                "personality_state": cw.get_personality_state(),
                "last_interaction": cw.last_interaction_turn,
            }
            for name, cw in session.co_workers.items()
        },
        "supervisor_state": session.supervisor.get_state() if session.supervisor else None,
        "source": "memory",
    }


@app.post("/session/{session_id}/reset")
async def reset_session(session_id: str):
    """Reset session state (clear memory, reset personality)."""
    session_mgr: SessionManager = app.state.session_manager
    session = session_mgr.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    session_mgr.reset_session(session_id)

    # End session in MongoDB
    await db.end_session(session_id)

    return {"status": "reset", "session_id": session_id}


@app.get("/simulation/{simulation_id}/co-workers")
async def list_co_workers(simulation_id: str):
    """List all available co-workers for a simulation."""
    from app.agents.registry import get_public_co_workers_for_simulation
    co_workers = get_public_co_workers_for_simulation(simulation_id)
    return {"simulation_id": simulation_id, "co_workers": co_workers}


# ─── MongoDB-specific endpoints ────────────────────────────────

@app.get("/sessions")
async def list_sessions(simulation_id: str = None, limit: int = 20):
    """List all sessions from MongoDB."""
    sessions = await db.list_sessions(simulation_id=simulation_id, limit=limit)
    return {"sessions": sessions, "count": len(sessions)}


@app.get("/session/{session_id}/conversation")
async def get_conversation(session_id: str, limit: int = 100):
    """Get full conversation history from MongoDB."""
    conversation = await db.get_conversation(session_id, limit=limit)
    return {"session_id": session_id, "conversation": conversation, "count": len(conversation)}


@app.get("/session/{session_id}/supervisor-logs")
async def get_supervisor_logs(session_id: str):
    """Get supervisor intervention history from MongoDB."""
    logs = await db.get_supervisor_logs(session_id)
    return {"session_id": session_id, "logs": logs, "count": len(logs)}


@app.get("/session/{session_id}/checkpoints")
async def get_checkpoints(session_id: str):
    """Get simulation checkpoints from MongoDB."""
    checkpoints = await db.get_checkpoints(session_id)
    return {"session_id": session_id, "checkpoints": checkpoints}


@app.get("/session/{session_id}/summary")
async def get_session_summary(session_id: str):
    """Get complete session summary (all data from MongoDB)."""
    summary = await db.get_session_summary(session_id)
    if not summary:
        raise HTTPException(status_code=404, detail="Session not found in database")
    return summary


# ─── Helper ────────────────────────────────────────────────────

def _find_coworker_id(session, coworker_name: str) -> str:
    """Find co-worker ID by name."""
    for cw_id, cw in session.co_workers.items():
        if cw.name == coworker_name:
            return cw_id
    return ""

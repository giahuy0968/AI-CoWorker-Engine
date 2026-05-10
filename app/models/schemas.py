"""
Pydantic models for request/response schemas.
"""

from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


class MoodLevel(str, Enum):
    """Co-worker mood states that affect dialogue tone."""
    FRIENDLY = "friendly"
    NEUTRAL = "neutral"
    IMPATIENT = "impatient"
    HOSTILE = "hostile"


class ChatRequest(BaseModel):
    """Request to send a message in the simulation."""
    session_id: str
    message: str
    target_co_worker: Optional[str] = Field(
        default=None,
        description="Specific co-worker to address. If None, orchestrator decides.",
    )


class CoWorkerResponse(BaseModel):
    """A single co-worker's response."""
    co_worker_name: str
    co_worker_role: str
    message: str
    mood: MoodLevel
    metadata: dict = Field(default_factory=dict)


class SupervisorAction(BaseModel):
    """Supervisor agent's intervention (if any)."""
    triggered: bool = False
    action: str = ""  # "hint", "redirect", "pace_adjust", "none"
    message: str = ""  # Injected hint for the co-worker to relay
    reason: str = ""


class ChatResponse(BaseModel):
    """Full response including co-worker reply and supervisor actions."""
    session_id: str
    turn: int
    co_worker_responses: list[CoWorkerResponse]
    supervisor_action: Optional[SupervisorAction] = None
    simulation_progress: dict = Field(default_factory=dict)


class SimulationConfig(BaseModel):
    """Configuration to initialize a simulation."""
    simulation_id: str = Field(
        description="ID of the simulation (e.g., 'gucci-leadership')"
    )
    active_co_workers: list[str] = Field(
        description="List of co-worker IDs to activate",
    )


class CoWorkerStatus(BaseModel):
    """Status of a co-worker in session."""
    name: str
    role: str
    personality_state: dict
    last_interaction_turn: int


class SessionResetRequest(BaseModel):
    session_id: str

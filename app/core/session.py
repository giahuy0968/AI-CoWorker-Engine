"""
Session Manager — manages conversation sessions and state.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from app.agents.co_worker import CoWorker
from app.agents.supervisor import SupervisorAgent


@dataclass
class ConversationTurn:
    """A single turn in the conversation history."""
    turn_number: int
    speaker: str  # "user" or co-worker name
    role: str
    content: str
    mood: str = "neutral"
    timestamp: datetime = field(default_factory=datetime.utcnow)
    metadata: dict = field(default_factory=dict)


@dataclass
class Session:
    """Represents an active simulation session."""
    session_id: str
    simulation_id: str
    active_co_workers: list[str] = field(default_factory=list)
    co_workers: dict[str, CoWorker] = field(default_factory=dict)
    supervisor: Optional[SupervisorAgent] = None
    conversation_history: list[ConversationTurn] = field(default_factory=list)
    turn_count: int = 0
    created_at: datetime = field(default_factory=datetime.utcnow)
    simulation_progress: dict = field(default_factory=dict)

    def add_turn(self, speaker: str, role: str, content: str, mood: str = "neutral", metadata: dict = None):
        self.turn_count += 1
        self.conversation_history.append(
            ConversationTurn(
                turn_number=self.turn_count,
                speaker=speaker,
                role=role,
                content=content,
                mood=mood,
                metadata=metadata or {},
            )
        )

    def get_recent_history(self, n: int = 10) -> list[ConversationTurn]:
        """Get the last n turns."""
        return self.conversation_history[-n:]

    def get_formatted_history(self, n: int = 10) -> str:
        """Format recent history as string for LLM context."""
        lines = []
        for turn in self.get_recent_history(n):
            lines.append(f"[Turn {turn.turn_number}] {turn.speaker} ({turn.role}): {turn.content}")
        return "\n".join(lines)


class SessionManager:
    """Manages all active sessions."""

    def __init__(self):
        self.sessions: dict[str, Session] = {}

    def create_session(self, simulation_id: str, active_co_workers: list[str]) -> Session:
        session_id = str(uuid.uuid4())[:8]
        session = Session(
            session_id=session_id,
            simulation_id=simulation_id,
            active_co_workers=list(active_co_workers),
        )
        self.sessions[session_id] = session
        return session

    def get_session(self, session_id: str) -> Optional[Session]:
        return self.sessions.get(session_id)

    def reset_session(self, session_id: str):
        if session_id in self.sessions:
            session = self.sessions[session_id]
            session.conversation_history.clear()
            session.turn_count = 0
            for cw in session.co_workers.values():
                cw.reset_state()
            if session.supervisor:
                session.supervisor.reset()

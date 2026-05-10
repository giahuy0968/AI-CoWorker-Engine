"""
Supervisor Agent — the "Director" Layer.

Invisible to the user, this agent monitors the conversation and:
1. Detects when the user is stuck or going in circles
2. Tracks simulation progress against objectives
3. Injects subtle hints through co-workers
4. Manages pacing (move conversation forward when needed)

Analogous to the "AI Director" in games like Left 4 Dead.
"""

from dataclasses import dataclass, field
from typing import Optional
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage

from app.models.schemas import SupervisorAction


@dataclass
class ProgressCheckpoint:
    """A checkpoint in the simulation that should be achieved."""
    checkpoint_id: str
    description: str
    module: str  # which module this belongs to
    achieved: bool = False
    evidence: str = ""  # what in the conversation shows this was achieved


class SupervisorAgent:
    """
    The invisible Director that monitors and guides the simulation.
    
    Key responsibilities:
    - Detect circular conversations (user asking same questions repeatedly)
    - Track progress against simulation objectives
    - Generate subtle hints to inject through co-workers
    - Manage pacing (push forward when stalled)
    """

    SYSTEM_PROMPT = """You are the Simulation Director — an invisible supervisor that monitors workplace simulations.

Your job:
1. Analyze the conversation to detect if the user is STUCK (repeating questions, no progress)
2. Track whether the user is meeting simulation objectives
3. When needed, generate a SUBTLE HINT that a co-worker can naturally deliver

Rules:
- NEVER appear directly to the user. You are invisible.
- Hints should feel natural — like a co-worker remembering something or volunteering info.
- Don't give away answers. Guide the user toward the right questions.
- If the user is doing well, stay silent (action: "none").
- Track circular patterns: if the same topic appears 3+ times without new insight, intervene.

Output format (JSON):
{
    "triggered": true/false,
    "action": "hint|redirect|pace_adjust|none",
    "hint_text": "The hint for the co-worker to relay (empty if not triggered)",
    "target_co_worker": "which co-worker should deliver the hint",
    "reason": "why you intervened",
    "progress_assessment": "brief assessment of user's progress"
}
"""

    def __init__(self, model_name: str = "gpt-4o-mini"):
        self._llm = None
        self._model_name = model_name
        self.checkpoints: list[ProgressCheckpoint] = []
        self._topic_history: list[str] = []  # Track topics discussed
        self._intervention_count: int = 0
        self._last_intervention_turn: int = 0

    @property
    def llm(self):
        if self._llm is None:
            import os
            self._llm = ChatOpenAI(
                model=self._model_name,
                temperature=0.3,
                max_tokens=512,
                openai_api_base=os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1"),
            )
        return self._llm

    def set_checkpoints(self, checkpoints: list[ProgressCheckpoint]):
        """Set simulation objectives to track."""
        self.checkpoints = checkpoints

    def get_state(self) -> dict:
        """Return current supervisor state."""
        return {
            "intervention_count": self._intervention_count,
            "topics_discussed": len(self._topic_history),
            "checkpoints_achieved": sum(1 for c in self.checkpoints if c.achieved),
            "checkpoints_total": len(self.checkpoints),
        }

    async def evaluate(
        self,
        conversation_history: str,
        current_turn: int,
        co_workers_available: list[str],
    ) -> SupervisorAction:
        """
        Evaluate the conversation and decide if intervention is needed.
        
        Returns a SupervisorAction. If triggered=False, no intervention.
        """
        # Don't intervene too frequently (at least 3 turns apart)
        if current_turn - self._last_intervention_turn < 3:
            return SupervisorAction(triggered=False, action="none")

        # Build evaluation prompt
        checkpoint_status = "\n".join(
            f"- {'✅' if c.achieved else '⬜'} [{c.module}] {c.description}"
            for c in self.checkpoints
        )
        topic_summary = ", ".join(self._topic_history[-10:])

        prompt = f"""Analyze this simulation conversation and decide if intervention is needed.

## Simulation Checkpoints
{checkpoint_status}

## Topics Discussed So Far
{topic_summary if topic_summary else "None yet"}

## Available Co-workers
{', '.join(co_workers_available)}

## Recent Conversation (last 15 turns)
{conversation_history[-3000:] if conversation_history else "No conversation yet"}

## Current Turn: {current_turn}

Analyze:
1. Is the user STUCK? (repeating questions, no new progress for 3+ turns)
2. Is the conversation CIRCULAR? (same topic discussed without resolution)
3. Are there OBJECTIVES that need nudging toward?
4. Should PACE be adjusted (too slow, needs to move forward)?

If intervention is needed, craft a natural hint that a co-worker would say.
If not, return triggered: false.
"""

        messages = [
            SystemMessage(content=self.SYSTEM_PROMPT),
            HumanMessage(content=prompt),
        ]

        response = await self.llm.ainvoke(messages)

        # Parse response (LLM returns JSON-like structure)
        import json
        try:
            result = json.loads(response.content)
        except json.JSONDecodeError:
            # Fallback: treat as no intervention
            return SupervisorAction(triggered=False, action="none")

        action = SupervisorAction(
            triggered=result.get("triggered", False),
            action=result.get("action", "none"),
            message=result.get("hint_text", ""),
            reason=result.get("reason", ""),
        )

        if action.triggered:
            self._intervention_count += 1
            self._last_intervention_turn = current_turn

        return action

    def record_topic(self, topic: str):
        """Record a topic discussed in the conversation."""
        self._topic_history.append(topic)

    def mark_checkpoint_achieved(self, checkpoint_id: str, evidence: str = ""):
        """Mark a simulation checkpoint as achieved."""
        for c in self.checkpoints:
            if c.checkpoint_id == checkpoint_id:
                c.achieved = True
                c.evidence = evidence
                break

    def reset(self):
        """Reset supervisor state."""
        self._topic_history.clear()
        self._intervention_count = 0
        self._last_intervention_turn = 0
        for c in self.checkpoints:
            c.achieved = False
            c.evidence = ""

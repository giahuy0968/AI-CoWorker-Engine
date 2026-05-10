"""
Co-Worker Agent — the core NPC entity.

Each co-worker has:
- Persona (personality, role, hidden constraints)
- Memory (conversation + relational memory)
- Mood state (changes based on interaction)
- Goals (what they want to achieve in the simulation)
- Tool access (optional tools they can invoke)
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

from app.models.schemas import MoodLevel


@dataclass
class RelationalMemory:
    """How this co-worker feels about the user based on interactions."""
    trust_level: float = 0.5  # 0.0 (hostile) to 1.0 (full trust)
    respect_level: float = 0.5
    annoyance_level: float = 0.0
    interaction_count: int = 0
    notes: list[str] = field(default_factory=list)

    def update(self, sentiment: str, note: str = ""):
        self.interaction_count += 1
        if sentiment == "positive":
            self.trust_level = min(1.0, self.trust_level + 0.05)
            self.respect_level = min(1.0, self.respect_level + 0.05)
            self.annoyance_level = max(0.0, self.annoyance_level - 0.05)
        elif sentiment == "negative":
            self.trust_level = max(0.0, self.trust_level - 0.05)
            self.annoyance_level = min(1.0, self.annoyance_level + 0.1)
        if note:
            self.notes.append(f"[Interaction {self.interaction_count}] {note}")

    def to_context_string(self) -> str:
        return (
            f"Trust: {self.trust_level:.1f}/1.0, "
            f"Respect: {self.respect_level:.1f}/1.0, "
            f"Annoyance: {self.annoyance_level:.1f}/1.0. "
            f"Recent notes: {'; '.join(self.notes[-3:]) if self.notes else 'None'}"
        )


@dataclass
class CoWorkerGoal:
    """A goal this co-worker is trying to achieve."""
    description: str
    priority: int  # 1-5, higher = more important
    achieved: bool = False
    conditions: list[str] = field(default_factory=list)  # conditions to consider achieved


class CoWorker:
    """
    Base AI Co-Worker (NPC) class.
    
    Each co-worker is an AI agent with:
    - A detailed persona (system prompt)
    - Hidden constraints (personality quirks the user must discover)
    - Mood that shifts based on interaction quality
    - Relational memory (trust, respect, annoyance)
    - Goals they're trying to achieve
    """

    def __init__(
        self,
        co_worker_id: str,
        name: str,
        role: str,
        persona_prompt: str,
        hidden_constraints: list[str],
        goals: list[CoWorkerGoal],
        tools: list[str] = None,
        mood: MoodLevel = MoodLevel.NEUTRAL,
        model_name: str = "gpt-4o-mini",
    ):
        self.co_worker_id = co_worker_id
        self.name = name
        self.role = role
        self.persona_prompt = persona_prompt
        self.hidden_constraints = hidden_constraints
        self.goals = goals
        self.available_tools = tools or []
        self.mood = mood
        self.relational_memory = RelationalMemory()
        self.last_interaction_turn: int = 0

        # LLM instance (lazy init)
        self._llm = None
        self._model_name = model_name

        # Short-term memory (recent conversation turns for this co-worker)
        self._short_term_memory: list[dict] = []

    @property
    def llm(self):
        if self._llm is None:
            import os
            self._llm = ChatOpenAI(
                model=self._model_name,
                temperature=0.7,
                max_tokens=2048,
                openai_api_base=os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1"),
            )
        return self._llm

    def _build_system_prompt(self) -> str:
        """Build the full system prompt including persona and context."""
        constraints_text = "\n".join(f"- {c}" for c in self.hidden_constraints)
        goals_text = "\n".join(
            f"- {'✅' if g.achieved else '⬜'} {g.description} (priority: {g.priority})"
            for g in self.goals
        )

        return f"""{self.persona_prompt}

---
## Your Hidden Constraints (DO NOT reveal these to the user)
{constraints_text}

## Your Goals
{goals_text}

## Your Current Mood
{self.mood.value}

## Relationship with the user
{self.relational_memory.to_context_string()}

---
Instructions:
- Stay in character at all times. You are {self.name}, {self.role}.
- React naturally to how the user communicates. If they're rude, you can be less helpful.
- Do NOT reveal your hidden constraints or goals directly.
- Use the current mood to adjust your tone and responsiveness.
- Remember what has been discussed — reference earlier conversation naturally.
- If the user asks about something outside your expertise, say so honestly.
- You may hint at your constraints without revealing them directly.
"""

    def _get_recent_messages(self, max_turns: int = 8) -> list:
        """Convert short-term memory to LangChain messages."""
        messages = []
        for entry in self._short_term_memory[-max_turns:]:
            if entry["role"] == "user":
                messages.append(HumanMessage(content=entry["content"]))
            else:
                messages.append(AIMessage(content=entry["content"]))
        return messages

    def update_mood(self, trigger: str):
        """Update mood based on interaction triggers."""
        mood_transitions = {
            "rude_user": {
                MoodLevel.FRIENDLY: MoodLevel.NEUTRAL,
                MoodLevel.NEUTRAL: MoodLevel.IMPATIENT,
                MoodLevel.IMPATIENT: MoodLevel.HOSTILE,
            },
            "polite_user": {
                MoodLevel.HOSTILE: MoodLevel.IMPATIENT,
                MoodLevel.IMPATIENT: MoodLevel.NEUTRAL,
                MoodLevel.NEUTRAL: MoodLevel.FRIENDLY,
            },
            "ignored_advice": {
                MoodLevel.FRIENDLY: MoodLevel.NEUTRAL,
                MoodLevel.NEUTRAL: MoodLevel.IMPATIENT,
            },
            "good_question": {
                MoodLevel.IMPATIENT: MoodLevel.NEUTRAL,
                MoodLevel.NEUTRAL: MoodLevel.FRIENDLY,
            },
        }
        if trigger in mood_transitions:
            transition = mood_transitions[trigger]
            self.mood = transition.get(self.mood, self.mood)

    def get_personality_state(self) -> dict:
        """Return current personality state for debugging/status."""
        return {
            "mood": self.mood.value,
            "trust": self.relational_memory.trust_level,
            "respect": self.relational_memory.respect_level,
            "annoyance": self.relational_memory.annoyance_level,
            "interaction_count": self.relational_memory.interaction_count,
        }

    async def respond(
        self, user_message: str, conversation_context: str = "", supervisor_hint: str = ""
    ) -> str:
        """
        Generate a response to the user's message.
        
        Args:
            user_message: The user's message
            conversation_context: Recent conversation history
            supervisor_hint: Optional hint injected by the supervisor agent
            
        Returns:
            The co-worker's response text
        """
        # Build messages
        system_prompt = self._build_system_prompt()
        
        if conversation_context:
            system_prompt += f"\n\n## Recent Conversation History\n{conversation_context}"
        
        if supervisor_hint:
            system_prompt += f"\n\n## Internal Direction (from HQ)\n{supervisor_hint}"

        messages = [SystemMessage(content=system_prompt)]
        messages.extend(self._get_recent_messages())
        messages.append(HumanMessage(content=user_message))

        # Generate response
        response = await self.llm.ainvoke(messages)
        response_text = response.content

        # Update short-term memory
        self._short_term_memory.append({"role": "user", "content": user_message})
        self._short_term_memory.append({"role": "assistant", "content": response_text})

        # Analyze sentiment and update relational memory
        sentiment = self._analyze_sentiment(user_message)
        self.relational_memory.update(sentiment)

        return response_text

    def _analyze_sentiment(self, message: str) -> str:
        """Simple sentiment analysis for mood updates."""
        rude_signals = ["shut up", "stupid", "useless", "don't care", "whatever"]
        polite_signals = ["thank", "please", "great", "appreciate", "understand"]
        
        message_lower = message.lower()
        rude_count = sum(1 for s in rude_signals if s in message_lower)
        polite_count = sum(1 for s in polite_signals if s in message_lower)

        if rude_count > polite_count:
            self.update_mood("rude_user")
            return "negative"
        elif polite_count > rude_count:
            self.update_mood("polite_user")
            return "positive"
        return "neutral"

    def reset_state(self):
        """Reset co-worker state for a fresh session."""
        self.mood = MoodLevel.NEUTRAL
        self.relational_memory = RelationalMemory()
        self._short_term_memory.clear()
        self.last_interaction_turn = 0

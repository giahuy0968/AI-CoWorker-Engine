"""
Tests for the AI Co-Worker Engine.
"""

import pytest
from app.agents.co_worker import CoWorker, RelationalMemory, CoWorkerGoal
from app.agents.registry import get_public_co_workers_for_simulation
from app.agents.supervisor import SupervisorAgent, ProgressCheckpoint
from app.core.orchestrator import Orchestrator
from app.models.schemas import MoodLevel


class TestRelationalMemory:
    """Test relational memory tracking."""

    def test_initial_state(self):
        mem = RelationalMemory()
        assert mem.trust_level == 0.5
        assert mem.respect_level == 0.5
        assert mem.annoyance_level == 0.0

    def test_positive_update(self):
        mem = RelationalMemory()
        mem.update("positive", "User was polite")
        assert mem.trust_level == 0.55
        assert mem.respect_level == 0.55
        assert mem.annoyance_level == 0.0

    def test_negative_update(self):
        mem = RelationalMemory()
        mem.update("negative", "User was rude")
        assert mem.trust_level == 0.45
        assert mem.annoyance_level == 0.1

    def test_multiple_updates_clamp(self):
        mem = RelationalMemory()
        for _ in range(20):
            mem.update("positive")
        assert mem.trust_level == 1.0
        assert mem.respect_level == 1.0

    def test_context_string(self):
        mem = RelationalMemory()
        mem.update("positive", "Good interaction")
        ctx = mem.to_context_string()
        assert "Trust:" in ctx
        assert "Good interaction" in ctx


class TestCoWorker:
    """Test co-worker agent."""

    def test_personality_state(self):
        cw = CoWorker(
            co_worker_id="test",
            name="Test Bot",
            role="Test Role",
            persona_prompt="You are a test bot.",
            hidden_constraints=["Constraint 1"],
            goals=[CoWorkerGoal(description="Goal 1", priority=3)],
        )
        state = cw.get_personality_state()
        assert state["mood"] == "neutral"
        assert state["trust"] == 0.5

    def test_mood_transitions(self):
        cw = CoWorker(
            co_worker_id="test",
            name="Test Bot",
            role="Test Role",
            persona_prompt="Test",
            hidden_constraints=[],
            goals=[],
        )
        assert cw.mood == MoodLevel.NEUTRAL
        cw.update_mood("rude_user")
        assert cw.mood == MoodLevel.IMPATIENT
        cw.update_mood("polite_user")
        assert cw.mood == MoodLevel.NEUTRAL

    def test_reset_state(self):
        cw = CoWorker(
            co_worker_id="test",
            name="Test Bot",
            role="Test Role",
            persona_prompt="Test",
            hidden_constraints=[],
            goals=[],
        )
        cw.update_mood("rude_user")
        cw.relational_memory.update("negative")
        cw.reset_state()
        assert cw.mood == MoodLevel.NEUTRAL
        assert cw.relational_memory.trust_level == 0.5


class TestSupervisor:
    """Test supervisor agent."""

    def test_checkpoints(self):
        supervisor = SupervisorAgent()
        checkpoints = [
            ProgressCheckpoint(
                checkpoint_id="test1",
                description="Test checkpoint",
                module="Module 1",
            )
        ]
        supervisor.set_checkpoints(checkpoints)
        assert len(supervisor.checkpoints) == 1
        assert supervisor.checkpoints[0].achieved is False

    def test_mark_achieved(self):
        supervisor = SupervisorAgent()
        checkpoints = [
            ProgressCheckpoint(
                checkpoint_id="test1",
                description="Test checkpoint",
                module="Module 1",
            )
        ]
        supervisor.set_checkpoints(checkpoints)
        supervisor.mark_checkpoint_achieved("test1", "Evidence here")
        assert supervisor.checkpoints[0].achieved is True

    def test_reset(self):
        supervisor = SupervisorAgent()
        supervisor._intervention_count = 5
        supervisor.reset()
        assert supervisor._intervention_count == 0


class TestSession:
    """Test session management."""

    def test_conversation_turns(self):
        from app.core.session import Session
        session = Session(session_id="test", simulation_id="test")
        session.add_turn(speaker="user", role="Taker", content="Hello")
        session.add_turn(speaker="Bot", role="CEO", content="Hi there")
        assert session.turn_count == 2
        assert len(session.conversation_history) == 2

    def test_formatted_history(self):
        from app.core.session import Session
        session = Session(session_id="test", simulation_id="test")
        session.add_turn(speaker="user", role="Taker", content="Hello")
        history = session.get_formatted_history()
        assert "Hello" in history

    def test_active_coworkers_are_stored(self):
        from app.core.session import SessionManager
        manager = SessionManager()
        session = manager.create_session("gucci-leadership", ["ceo", "chro"])
        assert session.active_co_workers == ["ceo", "chro"]


class TestRegistryAndOrchestrator:
    """Test public registry shape and orchestrator runtime behavior."""

    def test_public_registry_hides_private_prompt_data(self):
        co_workers = get_public_co_workers_for_simulation("gucci-leadership")
        assert co_workers
        assert "persona_prompt" not in co_workers[0]
        assert "hidden_constraints" not in co_workers[0]

    def test_orchestrator_loads_only_active_coworkers(self):
        from app.core.session import Session

        session = Session(
            session_id="test",
            simulation_id="gucci-leadership",
            active_co_workers=["ceo", "chro"],
        )
        orchestrator = Orchestrator()
        orchestrator.load_co_workers(session, "gucci-leadership", ["ceo", "chro"])

        assert set(session.co_workers.keys()) == {"ceo", "chro"}

    def test_progress_tracking_marks_checkpoint(self):
        from app.core.session import Session

        session = Session(session_id="test", simulation_id="gucci-leadership")
        orchestrator = Orchestrator()
        orchestrator.load_co_workers(session, "gucci-leadership", ["chro"])

        chro = session.co_workers["chro"]
        responses = [
            type(
                "ResponseStub",
                (),
                {
                    "message": (
                        "Our competency framework includes Vision, Entrepreneurship, "
                        "Passion, and Trust with behavior indicators."
                    )
                },
            )()
        ]

        orchestrator._update_progress_tracking(
            session,
            "Can you explain the competency framework with Vision, Entrepreneurship, Passion, and Trust?",
            [chro],
            responses,
        )

        checkpoints = {
            checkpoint.checkpoint_id: checkpoint
            for checkpoint in session.supervisor.checkpoints
        }
        assert checkpoints["competency_framework"].achieved is True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

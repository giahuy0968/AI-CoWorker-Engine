"""
Quick demo script — shows how the engine works without needing a running server.

Usage:
    export OPENAI_API_KEY=sk-...
    python demo.py
"""

import asyncio
import os
from dotenv import load_dotenv

load_dotenv()


async def demo():
    from app.agents.co_worker import CoWorker, CoWorkerGoal
    from app.agents.supervisor import SupervisorAgent, ProgressCheckpoint
    from app.core.session import Session
    from app.core.orchestrator import Orchestrator
    from app.models.schemas import SimulationConfig

    print("=" * 60)
    print("🤖 AI Co-Worker Engine — Demo")
    print("=" * 60)
    print()

    # 1. Initialize session
    print("📋 Step 1: Initialize simulation...")
    session = Session(session_id="demo", simulation_id="gucci-leadership")

    # 2. Load co-workers
    print("👥 Step 2: Load co-workers...")
    orchestrator = Orchestrator()
    orchestrator.load_co_workers(session, "gucci-leadership")

    for cw_id, cw in session.co_workers.items():
        print(f"   • {cw.name} ({cw.role})")

    # 3. Initialize supervisor
    print()
    print("👁️ Step 3: Initialize supervisor (Director)...")
    print(f"   Checkpoints: {len(session.supervisor.checkpoints)}")
    for cp in session.supervisor.checkpoints:
        print(f"   • [{cp.module}] {cp.description}")

    # 4. Simulate a conversation
    print()
    print("💬 Step 4: Simulate conversation...")
    print("-" * 60)

    test_messages = [
        "Hello, I'm new to Group HR. Can you tell me about the company?",
        "What is the Group DNA and how does it relate to brand autonomy?",
        "Can you explain the competency framework?",
    ]

    for msg in test_messages:
        print(f"\n🧑 User: {msg}")
        response = await orchestrator.process_turn(
            session=session,
            user_message=msg,
        )

        for resp in response.co_worker_responses:
            print(f"\n🤖 {resp.co_worker_name} ({resp.co_worker_role}):")
            print(f"   {resp.message[:200]}...")
            print(f"   [Mood: {resp.mood.value}]")

        if response.supervisor_action and response.supervisor_action.triggered:
            print(f"\n👁️ Director: {response.supervisor_action.action}")
            print(f"   Reason: {response.supervisor_action.reason}")

    # 5. Show final state
    print()
    print("=" * 60)
    print("📊 Final Session State:")
    print(f"   Turns: {session.turn_count}")
    for cw_id, cw in session.co_workers.items():
        state = cw.get_personality_state()
        print(f"   {cw.name}: mood={state['mood']}, trust={state['trust']:.1f}")
    if session.supervisor:
        sup_state = session.supervisor.get_state()
        print(f"   Director: {sup_state['intervention_count']} interventions")
    print("=" * 60)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        print("❌ Please set OPENAI_API_KEY environment variable")
        print("   export OPENAI_API_KEY=sk-...")
        exit(1)

    asyncio.run(demo())

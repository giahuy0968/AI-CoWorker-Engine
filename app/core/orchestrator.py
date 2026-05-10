"""
Orchestrator — the central routing layer.

This component:
1. Receives user messages
2. Routes them to the correct co-worker(s)
3. Invokes the supervisor for evaluation
4. Injects supervisor hints when needed
5. Returns consolidated responses
"""

from app.core.session import Session
from app.models.schemas import ChatResponse, CoWorkerResponse, SupervisorAction
from app.agents.supervisor import SupervisorAgent
from app.agents.registry import get_co_worker_instance, get_checkpoints_for_simulation


class Orchestrator:
    """
    Central orchestrator that manages multi-agent interactions.
    
    Think of it as the game engine's conversation manager:
    - Routes messages to the right NPC
    - Runs the Director (supervisor) check after each turn
    - Manages the flow of multi-co-worker conversations
    """

    def load_co_workers(
        self,
        session: Session,
        simulation_id: str,
        active_co_workers: list[str] | None = None,
    ):
        """Load co-workers into the session based on simulation config."""
        from app.agents.registry import get_co_workers_for_simulation

        available = get_co_workers_for_simulation(simulation_id)
        allowed_ids = set(active_co_workers or session.active_co_workers or [])
        selected_configs = [
            cw_config
            for cw_config in available
            if not allowed_ids or cw_config["id"] in allowed_ids
        ]

        if not selected_configs:
            raise ValueError(f"No co-workers available for simulation '{simulation_id}'")

        session.active_co_workers = [cw_config["id"] for cw_config in selected_configs]

        for cw_config in selected_configs:
            cw = get_co_worker_instance(cw_config["id"])
            session.co_workers[cw_config["id"]] = cw

        # Initialize supervisor with checkpoints
        import os
        model_name = os.getenv("MODEL_NAME", "gpt-4o-mini")
        session.supervisor = SupervisorAgent(model_name=model_name)
        checkpoints = get_checkpoints_for_simulation(simulation_id)
        session.supervisor.set_checkpoints(checkpoints)

    async def process_turn(
        self,
        session: Session,
        user_message: str,
        target_co_worker: str = None,
    ) -> ChatResponse:
        """
        Process a single conversation turn.
        
        Flow:
        1. Determine which co-worker(s) should respond
        2. Get conversation context
        3. Run supervisor evaluation
        4. Generate co-worker response(s) with optional supervisor hints
        5. Return consolidated response
        """
        session.add_turn(speaker="user", role="Simulation Taker", content=user_message)
        self._record_topics(session, user_message)

        # Step 1: Determine target co-worker(s)
        if target_co_worker and target_co_worker in session.co_workers:
            responding_cws = [session.co_workers[target_co_worker]]
        else:
            # If no target specified, route to the most relevant co-worker
            routed_cw = self._route_message(session, user_message)
            if routed_cw is None:
                raise ValueError("No active co-workers available to handle this turn")
            responding_cws = [routed_cw]

        # Step 2: Get conversation context
        context = session.get_formatted_history(n=15)

        # Step 3: Run supervisor evaluation
        supervisor_action = SupervisorAction(triggered=False)
        if session.supervisor:
            co_worker_names = list(session.co_workers.keys())
            supervisor_action = await session.supervisor.evaluate(
                conversation_history=context,
                current_turn=session.turn_count,
                co_workers_available=co_worker_names,
            )

        # Step 4: Generate co-worker responses
        responses = []
        for cw in responding_cws:
            hint = ""
            if supervisor_action.triggered and supervisor_action.message:
                # If supervisor wants a specific co-worker to deliver the hint
                if supervisor_action.action == "hint":
                    hint = f"[Internal direction] {supervisor_action.message}"

            cw.last_interaction_turn = session.turn_count
            response_text = await cw.respond(
                user_message=user_message,
                conversation_context=context,
                supervisor_hint=hint,
            )

            # Record in session
            session.add_turn(
                speaker=cw.name,
                role=cw.role,
                content=response_text,
                mood=cw.mood.value,
            )

            responses.append(
                CoWorkerResponse(
                    co_worker_name=cw.name,
                    co_worker_role=cw.role,
                    message=response_text,
                    mood=cw.mood,
                )
            )

        self._update_progress_tracking(session, user_message, responding_cws, responses)

        # Step 5: Build response
        return ChatResponse(
            session_id=session.session_id,
            turn=session.turn_count,
            co_worker_responses=responses,
            supervisor_action=supervisor_action if supervisor_action.triggered else None,
            simulation_progress=session.supervisor.get_state() if session.supervisor else {},
        )

    def _route_message(self, session: Session, message: str):
        """
        Smart routing: determine which co-worker should respond.
        
        Strategy:
        - Keywords matching co-worker expertise
        - Default to the first available co-worker
        """
        message_lower = message.lower()

        # Keyword-based routing
        routing_rules = {
            "ceo": ["mission", "vision", "strategy", "dna", "brand", "group", "autonomy", "culture"],
            "chro": ["hr", "talent", "competency", "framework", "development", "mobility", "coaching", "assessment"],
            "regional_manager": ["region", "rollout", "training", "communication", "local", "workshop", "europe", "asia"],
        }

        for cw_id, keywords in routing_rules.items():
            if cw_id in session.co_workers and any(kw in message_lower for kw in keywords):
                return session.co_workers[cw_id]

        # Default: return the first co-worker
        return list(session.co_workers.values())[0] if session.co_workers else None

    def _record_topics(self, session: Session, user_message: str):
        """Capture lightweight topic history for supervisor evaluations."""
        if not session.supervisor:
            return

        message_lower = user_message.lower()
        topic_keywords = {
            "group_dna": ["dna", "mission", "culture", "brand", "autonomy"],
            "competency_framework": ["competency", "framework", "vision", "entrepreneurship", "passion", "trust"],
            "feedback_and_coaching": ["360", "feedback", "coaching", "behavior"],
            "regional_rollout": ["region", "regional", "rollout", "local", "europe", "workshop"],
            "measurement": ["kpi", "kpis", "measure", "measurement", "adoption", "leading", "lagging"],
        }

        matched_topics = [
            topic
            for topic, keywords in topic_keywords.items()
            if any(keyword in message_lower for keyword in keywords)
        ]

        if not matched_topics:
            matched_topics = ["general"]

        for topic in matched_topics:
            session.supervisor.record_topic(topic)

    def _update_progress_tracking(
        self,
        session: Session,
        user_message: str,
        responding_cws: list,
        responses: list[CoWorkerResponse],
    ):
        """Mark checkpoints achieved using lightweight heuristics from the live turn."""
        if not session.supervisor:
            return

        combined_text = " ".join(
            [user_message.lower()] + [response.message.lower() for response in responses]
        )
        responding_ids = {cw.co_worker_id for cw in responding_cws}

        if self._contains_all(combined_text, ["autonomy", "group"]):
            self._mark_checkpoint(
                session,
                "problem_statement",
                "Captured tension between brand autonomy and group-level needs.",
            )

        if "ceo" in responding_ids and any(
            keyword in combined_text for keyword in ("dna", "mission", "culture", "autonomy")
        ):
            self._mark_checkpoint(
                session,
                "ceo_insights",
                "CEO conversation covered Group DNA, mission, or culture direction.",
            )

        if (
            ("competency" in combined_text or "framework" in combined_text)
            and self._contains_all(
                combined_text,
                ["vision", "entrepreneurship", "passion", "trust"],
            )
        ):
            self._mark_checkpoint(
                session,
                "competency_framework",
                "Competency framework captured all four Gucci leadership themes.",
            )

        if "360" in combined_text and any(
            keyword in combined_text
            for keyword in ("feedback", "rater", "raters", "anonymity", "anonymous", "scale")
        ):
            self._mark_checkpoint(
                session,
                "360_design",
                "Conversation covered the 360 feedback blueprint and evaluation setup.",
            )

        if "coaching" in combined_text and any(
            keyword in combined_text
            for keyword in ("behavior", "goal", "goals", "habit", "session", "sessions")
        ):
            self._mark_checkpoint(
                session,
                "coaching_program",
                "Coaching program discussed behavior change or follow-through mechanics.",
            )

        if "regional_manager" in responding_ids or any(
            keyword in combined_text
            for keyword in ("regional", "region", "local", "europe", "cultural", "culture")
        ):
            self._mark_checkpoint(
                session,
                "regional_insights",
                "Regional considerations or local rollout context were discussed.",
            )

        if any(
            keyword in combined_text
            for keyword in ("train-the-trainer", "rollout", "pilot", "phased", "cascade")
        ):
            self._mark_checkpoint(
                session,
                "rollout_plan",
                "Rollout mechanics were discussed, including phased or trainer-led adoption.",
            )

        if any(
            keyword in combined_text
            for keyword in ("kpi", "kpis", "measure", "measurement", "adoption", "leading", "lagging")
        ):
            self._mark_checkpoint(
                session,
                "measurement_plan",
                "Success metrics or adoption measurement plan were defined.",
            )

        session.simulation_progress = {
            checkpoint.checkpoint_id: {
                "achieved": checkpoint.achieved,
                "evidence": checkpoint.evidence,
            }
            for checkpoint in session.supervisor.checkpoints
        }

    def _mark_checkpoint(self, session: Session, checkpoint_id: str, evidence: str):
        """Mark a checkpoint once and preserve the first useful evidence."""
        for checkpoint in session.supervisor.checkpoints:
            if checkpoint.checkpoint_id == checkpoint_id and not checkpoint.achieved:
                session.supervisor.mark_checkpoint_achieved(checkpoint_id, evidence)
                break

    @staticmethod
    def _contains_all(text: str, keywords: list[str]) -> bool:
        return all(keyword in text for keyword in keywords)

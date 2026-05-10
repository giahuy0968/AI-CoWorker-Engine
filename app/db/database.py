"""
MongoDB Database Module

Stores:
- Sessions
- Conversation history
- Co-worker states (trust, respect, annoyance)
- Supervisor actions
- Simulation progress / checkpoints
"""

import os
from datetime import datetime
from typing import Optional
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from bson import ObjectId


class MongoDB:
    """MongoDB connection and operations manager."""

    def __init__(self):
        self.client: Optional[AsyncIOMotorClient] = None
        self.db: Optional[AsyncIOMotorDatabase] = None

    async def connect(self, uri: str = None, db_name: str = "ai_coworker_engine"):
        """Connect to MongoDB."""
        if uri is None:
            uri = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
        self.client = AsyncIOMotorClient(uri)
        self.db = self.client[db_name]

        # Create indexes
        await self._ensure_indexes()
        print(f"📦 MongoDB connected: {db_name}")

    async def disconnect(self):
        """Close MongoDB connection."""
        if self.client:
            self.client.close()
            print("📦 MongoDB disconnected")

    async def _ensure_indexes(self):
        """Create indexes for performance."""
        await self.db.sessions.create_index("session_id", unique=True)
        await self.db.sessions.create_index("simulation_id")
        await self.db.sessions.create_index("created_at")

        await self.db.conversations.create_index("session_id")
        await self.db.conversations.create_index([("session_id", 1), ("turn", 1)])

        await self.db.coworker_states.create_index(
            [("session_id", 1), ("coworker_id", 1)], unique=True
        )

        await self.db.supervisor_logs.create_index("session_id")
        await self.db.checkpoints.create_index(
            [("session_id", 1), ("checkpoint_id", 1)], unique=True
        )

    # ─── Sessions ──────────────────────────────────────────────

    async def create_session(self, session_id: str, simulation_id: str, active_co_workers: list[str]):
        """Create a new simulation session."""
        doc = {
            "session_id": session_id,
            "simulation_id": simulation_id,
            "active_co_workers": active_co_workers,
            "turn_count": 0,
            "status": "active",
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        }
        await self.db.sessions.insert_one(doc)
        return doc

    async def get_session(self, session_id: str) -> Optional[dict]:
        """Get session by ID."""
        return await self.db.sessions.find_one({"session_id": session_id})

    async def update_session_turn(self, session_id: str, turn_count: int):
        """Update session turn count."""
        await self.db.sessions.update_one(
            {"session_id": session_id},
            {"$set": {"turn_count": turn_count, "updated_at": datetime.utcnow()}},
        )

    async def end_session(self, session_id: str):
        """Mark session as ended."""
        await self.db.sessions.update_one(
            {"session_id": session_id},
            {"$set": {"status": "ended", "updated_at": datetime.utcnow()}},
        )

    async def list_sessions(self, simulation_id: str = None, limit: int = 20) -> list[dict]:
        """List sessions, optionally filtered by simulation."""
        query = {}
        if simulation_id:
            query["simulation_id"] = simulation_id
        cursor = self.db.sessions.find(query).sort("created_at", -1).limit(limit)
        results = await cursor.to_list(length=limit)
        for r in results:
            r["_id"] = str(r["_id"])
        return results

    # ─── Conversations ─────────────────────────────────────────

    async def save_turn(self, session_id: str, turn: int, speaker: str, role: str,
                        content: str, mood: str = "neutral", metadata: dict = None):
        """Save a conversation turn."""
        doc = {
            "session_id": session_id,
            "turn": turn,
            "speaker": speaker,
            "role": role,
            "content": content,
            "mood": mood,
            "metadata": metadata or {},
            "timestamp": datetime.utcnow(),
        }
        await self.db.conversations.insert_one(doc)
        return doc

    async def get_conversation(self, session_id: str, limit: int = 50) -> list[dict]:
        """Get conversation history for a session."""
        cursor = self.db.conversations.find(
            {"session_id": session_id}
        ).sort("turn", 1).limit(limit)
        results = await cursor.to_list(length=limit)
        # Convert ObjectId to string for JSON serialization
        for r in results:
            r["_id"] = str(r["_id"])
        return results

    async def get_recent_conversation(self, session_id: str, n: int = 10) -> list[dict]:
        """Get the last n turns of conversation."""
        cursor = self.db.conversations.find(
            {"session_id": session_id}
        ).sort("turn", -1).limit(n)
        results = await cursor.to_list(length=n)
        for r in results:
            r["_id"] = str(r["_id"])
        return list(reversed(results))

    # ─── Co-worker States ──────────────────────────────────────

    async def save_coworker_state(self, session_id: str, coworker_id: str,
                                   name: str, role: str, state: dict):
        """Save/update co-worker personality state."""
        await self.db.coworker_states.update_one(
            {"session_id": session_id, "coworker_id": coworker_id},
            {
                "$set": {
                    "name": name,
                    "role": role,
                    "mood": state.get("mood", "neutral"),
                    "trust": state.get("trust", 0.5),
                    "respect": state.get("respect", 0.5),
                    "annoyance": state.get("annoyance", 0.0),
                    "interaction_count": state.get("interaction_count", 0),
                    "updated_at": datetime.utcnow(),
                },
                "$setOnInsert": {
                    "session_id": session_id,
                    "coworker_id": coworker_id,
                    "created_at": datetime.utcnow(),
                },
            },
            upsert=True,
        )

    async def get_coworker_states(self, session_id: str) -> list[dict]:
        """Get all co-worker states for a session."""
        cursor = self.db.coworker_states.find({"session_id": session_id})
        results = await cursor.to_list(length=50)
        for r in results:
            r["_id"] = str(r["_id"])
        return results

    # ─── Supervisor Logs ───────────────────────────────────────

    async def save_supervisor_action(self, session_id: str, turn: int, action: dict):
        """Log a supervisor intervention."""
        doc = {
            "session_id": session_id,
            "turn": turn,
            "triggered": action.get("triggered", False),
            "action_type": action.get("action", "none"),
            "message": action.get("message", ""),
            "reason": action.get("reason", ""),
            "timestamp": datetime.utcnow(),
        }
        await self.db.supervisor_logs.insert_one(doc)
        return doc

    async def get_supervisor_logs(self, session_id: str) -> list[dict]:
        """Get supervisor intervention history."""
        cursor = self.db.supervisor_logs.find({"session_id": session_id}).sort("turn", 1)
        results = await cursor.to_list(length=100)
        for r in results:
            r["_id"] = str(r["_id"])
        return results

    # ─── Checkpoints ───────────────────────────────────────────

    async def save_checkpoint(self, session_id: str, checkpoint_id: str,
                               description: str, module: str,
                               achieved: bool = False, evidence: str = ""):
        """Save/update a simulation checkpoint."""
        await self.db.checkpoints.update_one(
            {"session_id": session_id, "checkpoint_id": checkpoint_id},
            {
                "$set": {
                    "achieved": achieved,
                    "evidence": evidence,
                    "updated_at": datetime.utcnow(),
                },
                "$setOnInsert": {
                    "session_id": session_id,
                    "checkpoint_id": checkpoint_id,
                    "description": description,
                    "module": module,
                    "created_at": datetime.utcnow(),
                },
            },
            upsert=True,
        )

    async def get_checkpoints(self, session_id: str) -> list[dict]:
        """Get all checkpoints for a session."""
        cursor = self.db.checkpoints.find({"session_id": session_id})
        results = await cursor.to_list(length=50)
        for r in results:
            r["_id"] = str(r["_id"])
        return results

    # ─── Analytics ─────────────────────────────────────────────

    async def get_session_summary(self, session_id: str) -> dict:
        """Get a complete summary of a session."""
        session = await self.get_session(session_id)
        if not session:
            return None

        conversations = await self.get_conversation(session_id, limit=100)
        coworker_states = await self.get_coworker_states(session_id)
        supervisor_logs = await self.get_supervisor_logs(session_id)
        checkpoints = await self.get_checkpoints(session_id)

        session["_id"] = str(session["_id"])

        return {
            "session": session,
            "conversations": conversations,
            "coworker_states": coworker_states,
            "supervisor_logs": supervisor_logs,
            "checkpoints": checkpoints,
            "stats": {
                "total_turns": len(conversations),
                "supervisor_interventions": sum(1 for l in supervisor_logs if l["triggered"]),
                "checkpoints_achieved": sum(1 for c in checkpoints if c["achieved"]),
                "checkpoints_total": len(checkpoints),
            },
        }


# Singleton instance
db = MongoDB()

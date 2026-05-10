# AI Co-Worker Engine

Edtronaut AI Engineer Intern take-home assignment.

This project is a lightweight NPC-style engine for workplace simulations. It runs a Gucci leadership scenario with multiple AI co-workers, an invisible supervisor agent, session memory, and a FastAPI API/UI layer for demoing the experience end to end.

The goal is not a full production platform. The goal is to show the minimum viable architecture for multi-agent simulation, routing, memory/state, and basic persistence.

## Project Overview

- Multiple AI co-workers with distinct personas, goals, hidden constraints, and mood.
- A central orchestrator that routes the user to the most relevant co-worker.
- An invisible supervisor/director layer that tracks progress and injects subtle nudges.
- Session memory and relational state that evolve over the conversation.
- Basic MongoDB persistence for sessions, turns, co-worker state, supervisor logs, and checkpoints.
- A small FastAPI app with a browser UI and JSON endpoints.

## Architecture Summary

- `FastAPI app`: handles startup, HTTP routes, session lifecycle, and persistence hooks.
- `Orchestrator`: receives each user turn, routes it to the right co-worker, runs the supervisor check, and returns the combined response.
- `Co-worker agents`: each co-worker has a persona prompt, mood, short-term memory, relational memory, and goals.
- `Supervisor agent`: evaluates progress, detects when the user is stuck, and generates internal hints for a co-worker to deliver naturally.
- `Session and state layer`: stores in-memory conversation history, active co-workers, turn count, and simulation progress for the live session.
- `MongoDB layer`: stores the basic audit trail and state needed to inspect or revisit completed sessions.

High-level architecture diagram:

![NPC Engine Architecture](Flow-Chart.jpeg)

## Tech Stack

- Python 3.11
- FastAPI
- Uvicorn
- Pydantic
- LangChain + `langchain-openai`
- OpenAI-compatible LLM APIs
- MongoDB via `motor` / `pymongo`
- Simple static frontend served by FastAPI

## Source Code Guide

- `app/main.py`: FastAPI entrypoint, lifespan setup, and HTTP endpoints.
- `app/core/orchestrator.py`: main routing and multi-agent turn handling.
- `app/core/session.py`: in-memory session model, conversation turns, and reset logic.
- `app/agents/co_worker.py`: co-worker agent model, mood logic, relational memory, and response generation.
- `app/agents/supervisor.py`: supervisor/director logic and progress checkpoints.
- `app/agents/registry.py`: simulation-specific persona definitions and checkpoint registry.
- `app/db/database.py`: MongoDB connection manager and CRUD helpers.
- `app/models/schemas.py`: request/response schemas.
- `static/index.html`: lightweight browser UI.
- `tests/test_engine.py`: baseline tests for memory, supervisor, session, registry, and orchestrator behavior.
- `demo.py`: simple script to exercise the engine without running the web server.

## Environment

Create a `.env` file based on `.env.example`.

Required variables:

```env
OPENAI_API_KEY=your-api-key
MODEL_NAME=your-model-name
```

Optional variables:

```env
OPENAI_API_BASE=https://api.openai.com/v1
MONGO_URI=mongodb://127.0.0.1:27017/
HOST=0.0.0.0
PORT=8000
```

If you use an OpenAI-compatible provider, set both `OPENAI_API_KEY` and `OPENAI_API_BASE`.

## How To Run

1. Create and activate a virtual environment.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

2. Install dependencies.

```bash
pip install -r requirements.txt
pip install pytest
```

3. Start MongoDB locally if you want persistence.

```bash
brew services start mongodb-community
```

If you already run MongoDB elsewhere, just point `MONGO_URI` to that instance.

4. Start the API server.

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

5. Open the app or API docs.

- `http://localhost:8000`
- `http://localhost:8000/docs`

Optional demo script:

```bash
python demo.py
```

## API Endpoints

- `GET /`: serves the static frontend if present, otherwise returns service metadata.
- `GET /health`: simple health check.
- `POST /simulation/init`: creates a new simulation session and loads the selected co-workers.
- `POST /chat`: sends one user turn through the orchestrator and returns the responding co-worker output.
- `GET /session/{session_id}/status`: returns current in-memory session state, or MongoDB-backed historical status if the live session is gone.
- `POST /session/{session_id}/reset`: clears live session memory and marks the stored session as ended.
- `GET /simulation/{simulation_id}/co-workers`: lists public co-worker metadata for a simulation.
- `GET /sessions`: lists persisted sessions from MongoDB.
- `GET /session/{session_id}/conversation`: returns stored conversation history from MongoDB.
- `GET /session/{session_id}/supervisor-logs`: returns stored supervisor interventions.
- `GET /session/{session_id}/checkpoints`: returns stored checkpoint progress.
- `GET /session/{session_id}/summary`: returns an aggregated session summary across all stored collections.

Example flow:

```bash
curl -X POST http://localhost:8000/simulation/init \
  -H "Content-Type: application/json" \
  -d '{"simulation_id":"gucci-leadership","active_co_workers":["ceo","chro"]}'
```

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"session_id":"<session-id>","message":"What is the Group DNA?","target_co_worker":"ceo"}'
```

```bash
curl http://localhost:8000/session/<session-id>/status
```

## Current Simulation

The included scenario is `gucci-leadership`.

- `ceo`: Marco Bellini, strategic vision and Group DNA.
- `chro`: Sophie Laurent, competency framework, feedback, and coaching.
- `regional_manager`: Elena Vasquez, rollout, change risk, and adoption.

## Testing

Run:

```bash
source .venv/bin/activate
pytest tests/ -q
```

What the current tests cover:

- relational memory updates
- co-worker mood transitions and reset behavior
- supervisor checkpoint tracking
- session turn/history behavior
- registry privacy for public co-worker metadata
- orchestrator active co-worker loading and checkpoint progress heuristics

## Future Improvements

- add stronger structured output parsing and retry logic for supervisor LLM responses
- persist and restore full live session state back into memory after server restart
- add authentication, rate limiting, and better error handling for public API use
- improve routing beyond keyword heuristics with intent classification
- add richer long-term memory retrieval instead of only short-term turn context
- add integration tests against a real MongoDB instance and mocked LLM responses
- support multiple simulations and externalized prompt/config files

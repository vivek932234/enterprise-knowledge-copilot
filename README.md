# Enterprise Knowledge & Action Copilot

Full-stack Generative AI and Agentic AI platform built with **FastAPI**, **React + TypeScript**, **PostgreSQL 17 (`pgvector`)**, **Redis 7**, **Celery**, **Google Gemini**, **LangGraph**, **MCP**, **Ragas**, and **Langfuse**.

> **Status:** `Phase 1 — Project foundation` complete and verified. Ready to begin `Phase 2 — Authentication and database`.

## Repository Layout

```text
enterprise-knowledge-copilot/
├── backend/              # FastAPI API, SQLAlchemy 2.x, Alembic, Celery worker, tests
│   ├── app/
│   │   ├── api/v1/       # health, system status (domain routers added in Phases 2–8)
│   │   ├── core/         # config (URL.create()), database, redis, logging, exceptions
│   │   ├── models/       # SQLAlchemy declarative base & mixins
│   │   ├── schemas/      # Shared Pydantic response schemas
│   │   ├── workers/      # Celery app & system ping task
│   │   └── ai/           # Modular packages for LLM, embeddings, RAG, agents, eval
│   ├── migrations/       # Alembic environment & revisions
│   ├── tests/            # pytest suite
│   ├── Dockerfile        # python:3.12-slim + Tesseract OCR + Poppler
│   └── requirements.txt
├── frontend/             # React 19 + TypeScript + Vite + Tailwind CSS v4 + Zustand + Query
│   ├── src/
│   ├── Dockerfile        # dev (Vite) & prod (Nginx SSE-safe) stages
│   └── nginx.conf
├── docker-compose.yml    # postgres, redis, backend, celery_worker, frontend
├── .env.example          # Canonical environment template (never commit `.env`)
└── PROJECT_REQUIREMENTS.md
```

## Prerequisites

- Docker Desktop with Docker Compose v2+
- Python 3.12 (for local backend development/tests outside Docker)
- Node.js 22+ and npm (on Windows PowerShell with default execution policy, use `npm.cmd` and `npx.cmd`)
- Tesseract OCR and Poppler are pre-installed inside the backend Docker image (`backend/Dockerfile`)

## Environment Setup

1. Copy `.env.example` to `.env` (if not already present) and set at least `POSTGRES_PASSWORD`.
2. Prefer component variables (`POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`). The backend constructs database URLs with `sqlalchemy.engine.URL.create()` so special characters in passwords never break parsing.
3. Optional integrations stay cleanly unconfigured/disabled until needed:
   - `JWT_SECRET_KEY`: generate a 32+ char secret before Phase 2 authentication (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).
   - `GEMINI_API_KEY`: required starting Phase 5.
   - `LANGFUSE_ENABLED=false`: Langfuse Cloud tracing remains gracefully disabled until `LANGFUSE_ENABLED=true`, `LANGFUSE_PUBLIC_KEY`, and `LANGFUSE_SECRET_KEY` are set.

## Running with Docker Compose

```powershell
# Start full stack (builds backend, celery_worker, and frontend)
docker compose up -d --build

# Check container status
docker compose ps

# Apply database migrations (enables pgvector extension)
docker compose exec backend alembic upgrade head

# Check current migration revision
docker compose exec backend alembic current
```

Endpoints:

- Frontend UI: http://localhost:5173
- Backend OpenAPI Docs: http://localhost:8000/docs
- Liveness: http://localhost:8000/health and http://localhost:8000/api/v1/health
- Readiness (PostgreSQL + pgvector + Redis): http://localhost:8000/api/v1/health/ready
- Non-secret Integration Status: http://localhost:8000/api/v1/system/status

## Running Tests Locally

### Backend

```powershell
cd backend
..\.venv\Scripts\ruff.exe check app tests migrations
..\.venv\Scripts\pytest.exe -v
```

### Frontend (Windows PowerShell safe)

```powershell
cd frontend
npm.cmd run typecheck
npm.cmd test
npm.cmd run build
```

## Notes

- Never commit `.env`, API keys, tokens, or certificates.
- Existing PostgreSQL and Redis data live in Docker named volumes (`postgres_data`, `redis_data`).
- If PostgreSQL rejects connections with `password authentication failed` after editing `POSTGRES_PASSWORD` in `.env`, the password hash stored inside the pre-existing `postgres_data` volume no longer matches `.env`. Align it without deleting data (or revert `.env` to match the volume).

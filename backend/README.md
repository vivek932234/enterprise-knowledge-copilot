# Backend — Enterprise Knowledge & Action Copilot

Modular FastAPI backend backed by PostgreSQL 17 (`pgvector`), Redis 7, and Celery.

## Local Setup (outside Docker)

1. Ensure PostgreSQL and Redis are running (`docker compose up -d postgres redis`).
2. Copy `.env.example` from the repository root to `.env` and fill in required values.
3. Activate `.venv` and install dev dependencies:
   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
   ```
4. Apply migrations from `backend/`:
   ```powershell
   alembic upgrade head
   ```
5. Run API:
   ```powershell
   uvicorn app.main:app --reload --port 8000
   ```
6. Run tests:
   ```powershell
   pytest
   ```

Database URLs are constructed via `sqlalchemy.engine.URL.create()` in `app/core/config.py`
so special characters in `POSTGRES_PASSWORD` work without manual URL-encoding.

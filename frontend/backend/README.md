# Backend

Member 4 owns this FastAPI integration hub. It validates canonical events, stores them and incident reports, groups high/critical events per active service, and coordinates explicit AI analysis. Set `DATABASE_URL` and `AI_ENGINE_URL` via environment. Run from repository root with `pip install -r backend/requirements.txt`, `PYTHONPATH=backend uvicorn app.main:app --reload --app-dir backend`; OpenAPI is at `/docs`. Tests: `PYTHONPATH=backend pytest backend/tests`. SQLite is the local fallback; Compose uses PostgreSQL. Database migrations and authentication are future work.

FROM python:3.12.10-slim
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/alembic.ini ./alembic.ini
COPY backend/alembic ./alembic
COPY shared ./shared
ENV PYTHONPATH=/app
ENV EVENT_SCHEMA_PATH=/app/shared/schemas/event.schema.json
ENV ANALYSIS_REQUEST_SCHEMA=/app/shared/schemas/analysis-request.schema.json
ENV ANALYSIS_RESPONSE_SCHEMA=/app/shared/schemas/analysis-response.schema.json
EXPOSE 8000
# Apply database migrations before serving (set RUN_MIGRATIONS=0 to skip, e.g. for the manual baseline procedure).
CMD ["sh", "-c", "if [ \"${RUN_MIGRATIONS:-1}\" = \"1\" ]; then alembic upgrade head; fi && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]

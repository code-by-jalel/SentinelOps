FROM python:3.12.10-slim
WORKDIR /app
COPY ai-engine/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY ai-engine/app ./app
COPY shared ./shared
ENV ANALYSIS_REQUEST_SCHEMA=/app/shared/schemas/analysis-request.schema.json
ENV ANALYSIS_RESPONSE_SCHEMA=/app/shared/schemas/analysis-response.schema.json
ENV EVENT_SCHEMA=/app/shared/schemas/event.schema.json
EXPOSE 8001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]

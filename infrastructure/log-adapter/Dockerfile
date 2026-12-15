FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
WORKDIR /app
COPY log-adapter/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY common ./common
COPY log-adapter/log_adapter ./log_adapter
RUN useradd --system --uid 10001 appuser
USER appuser
EXPOSE 8202
CMD ["uvicorn", "log_adapter.main:app", "--host", "0.0.0.0", "--port", "8202", "--no-access-log"]

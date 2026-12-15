FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
WORKDIR /app
COPY alert-adapter/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY common ./common
COPY alert-adapter/alert_adapter ./alert_adapter
RUN useradd --system --uid 10001 appuser
USER appuser
EXPOSE 8201
CMD ["uvicorn", "alert_adapter.main:app", "--host", "0.0.0.0", "--port", "8201", "--no-access-log"]

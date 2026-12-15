FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
WORKDIR /app
COPY demo-app/user-service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY common ./common
COPY demo-app/user-service/user_service ./user_service
RUN useradd --system --uid 10001 appuser
USER appuser
EXPOSE 8101
CMD ["uvicorn", "user_service.main:app", "--host", "0.0.0.0", "--port", "8101", "--no-access-log"]

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
WORKDIR /app
COPY demo-app/payment-service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY common ./common
COPY demo-app/payment-service/payment_service ./payment_service
RUN useradd --system --uid 10001 appuser
USER appuser
EXPOSE 8102
CMD ["uvicorn", "payment_service.main:app", "--host", "0.0.0.0", "--port", "8102", "--no-access-log"]

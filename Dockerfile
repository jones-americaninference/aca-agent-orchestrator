FROM python:3.12-slim

WORKDIR /app

# Install deps first for layer caching
COPY pyproject.toml ./
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir .

COPY app ./app

EXPOSE 8000

# Health: GET /health. Webhook: POST /api/github/webhook
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

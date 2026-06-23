FROM python:3.11-slim

WORKDIR /app

# Install dependencies first (layer-cached separately from app code)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code and assets
COPY app/ ./app/

EXPOSE 8000

# Pre-load models on startup via uvicorn's startup event hook;
# the --workers 1 is intentional — the thread pool inside the app
# handles concurrency for CPU-bound inference.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]

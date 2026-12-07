# Production Dockerfile for Render deployment
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install dependencies first for better layer caching
COPY requirements.txt .
RUN pip install --upgrade pip && pip install --no-cache-dir -r requirements.txt

# Copy application code and seeded database
COPY app ./app
COPY uploads ./uploads
COPY loagma.db ./loagma.db

# Ensure runtime directories exist and are writable
RUN mkdir -p /app/uploads /app/app/static

EXPOSE 8000

# Render injects $PORT dynamically (defaults to 8000 locally)
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]

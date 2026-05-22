FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y git curl && rm -rf /var/lib/apt/lists/*

# Upgrade build tools first (python:3.11-slim ships with old setuptools)
RUN pip install --no-cache-dir --upgrade pip setuptools wheel

# Install deps — layer is cached unless pyproject.toml changes
COPY pyproject.toml .
RUN pip install --no-cache-dir .

# Copy app source
COPY . .

# Pre-create output directories
RUN mkdir -p docs/qa_reports repos qdrant_storage

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

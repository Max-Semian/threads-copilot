FROM python:3.12-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Expose port
EXPOSE 8000

# Default: start API server
# Override with SERVICE_TYPE=worker for scheduler worker
CMD ["sh", "-c", "if [ \"$SERVICE_TYPE\" = \"worker\" ]; then python -m services.scheduler; else uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}; fi"]

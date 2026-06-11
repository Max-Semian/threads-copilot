FROM python:3.12-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY threads_platform/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY threads_platform/ .

# Copy frontend (SPA) — mounted at /frontend in the container
COPY frontend/ /frontend/

# Entrypoint
COPY threads_platform/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

# Expose port
EXPOSE 8000

# Start (default: api, override with SERVICE_TYPE=worker)
ENTRYPOINT ["/app/entrypoint.sh"]

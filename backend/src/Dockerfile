# Build context is backend/ (see docker-compose.yml): the service needs both src/ and config/.
#   docker build -f backend/src/Dockerfile backend
FROM python:3.12.16-slim@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# Same layout as the repository, because the code finds config/ and .cache/ relative to itself.
WORKDIR /app/src

# Install system dependencies (curl for healthchecks)
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

# Copy requirements and install
COPY src/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code and the pattern definitions it loads at runtime
COPY config /app/config
COPY src .

# Run as an unprivileged user that can write only to the DFA cache
RUN useradd --uid 10001 --no-create-home appuser \
    && mkdir /app/.cache \
    && chown appuser /app/.cache
USER appuser

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Run with uvicorn
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]

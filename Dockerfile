# Multi-stage production Dockerfile for Gemini FMCMS
FROM python:3.12-slim AS builder

WORKDIR /app

# Install build dependencies for FreeTDS and compiled wheels
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    freetds-dev \
    freetds-bin \
    libssl-dev \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# Final runtime image
FROM python:3.12-slim AS runner

WORKDIR /app

# Install FreeTDS runtime libraries for SQL Server connectivity
RUN apt-get update && apt-get install -y --no-install-recommends \
    freetds-bin \
    libsybdb5 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy installed python packages from builder stage
COPY --from=builder /root/.local /root/.local
ENV PATH=/root/.local/bin:$PATH
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# Copy application source code
COPY app ./app
COPY gunicorn_conf.py .
COPY run.py .
COPY .env.example .

EXPOSE 8090

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8090/api/v1/health || exit 1

CMD ["gunicorn", "-c", "gunicorn_conf.py", "app.main:app"]

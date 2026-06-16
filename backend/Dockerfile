# syntax=docker/dockerfile:1
# ----- build stage: install deps into an isolated venv -----
FROM python:3.11-slim AS builder
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

# Toolchain for any sdist that lacks a wheel; lives only in the build stage.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install -r requirements.txt

# ----- runtime stage: minimal image, no build tools, non-root -----
FROM python:3.11-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    STORAGE_LOCAL_DIR=/data/uploads

# Unprivileged runtime user.
RUN groupadd --system app && useradd --system --gid app --home-dir /app app

# The virtualenv from the build stage (no pip cache, no apt toolchain).
COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY . .

# Writable upload dir owned by the runtime user.
RUN mkdir -p /data/uploads && chown -R app:app /app /data
USER app

EXPOSE 8000

# Liveness: hit the in-process /health endpoint with the stdlib (no curl needed).
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health').status==200 else 1)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

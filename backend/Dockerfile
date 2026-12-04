FROM python:3.12-slim

WORKDIR /app

# curl is used by the health check; libgl/glib are needed by Pillow/onnxruntime wheels.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Application code and model artifacts
COPY . .

# Run as an unprivileged user; uploads and models are the only writable paths.
RUN useradd --create-home --uid 10001 ankur \
    && mkdir -p uploads models_weights \
    && chown -R ankur:ankur /app/uploads /app/models_weights
USER ankur

ENV ENVIRONMENT=production
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD curl -fsS http://localhost:8000/api/v1/health || exit 1

# One worker on purpose: the active-model routing and rate limits live in process memory,
# so several workers would disagree after an admin changes a model.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]

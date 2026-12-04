# Ankur, the whole product in one image: the React app is built here and served by the API process.
#
#   git lfs pull                       # the .onnx model files live in Git LFS; the build fails clearly without them
#   docker build -t ankur .
#   docker run -p 8000:8000 -e SECRET_KEY=<long random string> ankur
#
# Open http://localhost:8000. See DEPLOYMENT.md for hosting (Hugging Face Spaces, any container host).

# ---- 1. build the web app ---------------------------------------------------------------
FROM node:22-slim AS web
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
COPY index.html tsconfig.json vite.config.ts ./
COPY public ./public
COPY src ./src
RUN npm run build

# ---- 2. API + models + built web app ----------------------------------------------------
FROM python:3.12-slim
WORKDIR /app

# curl for the health check; libgl/glib are needed by the Pillow and ONNX Runtime wheels.
RUN apt-get update && apt-get install -y --no-install-recommends curl libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .
COPY --from=web /web/dist /app/frontend_dist

# Fail the build, with a clear message, if the model files are Git LFS pointer stubs.
RUN python -c "import pathlib,sys; bad=[p.name for p in pathlib.Path('models_weights').glob('*.onnx*') if p.stat().st_size<1024]; sys.exit('Model files are Git LFS pointers: %s. Run git lfs pull before building.' % bad) if bad else None"

# UID 1000 is what Hugging Face Spaces runs containers as; it works everywhere else too.
# /app/data is the one place that needs to persist (SQLite file and signed-in users' photos).
RUN useradd --create-home --uid 1000 ankur \
    && mkdir -p /app/data/uploads \
    && chown -R ankur:ankur /app/data /app/models_weights
USER ankur

ENV ENVIRONMENT=production \
    FRONTEND_DIST=/app/frontend_dist \
    DATABASE_URL=sqlite:////app/data/ankur.db \
    UPLOAD_DIR=/app/data/uploads \
    PORT=8000
EXPOSE 8000
VOLUME ["/app/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD curl -fsS "http://localhost:${PORT}/api/v1/health" || exit 1

# One worker on purpose: active-model routing and rate-limit counters live in process memory.
# SECRET_KEY is required (ENVIRONMENT=production); the container refuses to start without it.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --workers 1"]

# Ankur — Deployment & Operations

## 1. Architecture

```mermaid
flowchart TD
    User["Browser"] -->|"React SPA"| Frontend["Vite build (static files)"]
    Frontend -->|"/api/v1, Bearer token"| Backend["FastAPI (single worker)"]
    subgraph Backend
        Auth["Auth, profiles"]
        Farms["Fields, notes, cycles"]
        Vision["Crop scans -> ONNX Runtime (CPU)"]
        Weather["Weather -> Open-Meteo"]
        Registry["Model registry (admin)"]
    end
    Backend --> DB[("SQLite (dev) / Postgres")]
    Backend --> Files[("uploads/ : signed-in users' photos only")]
```

## 2. Local development

See the README quick start. Settings come from `backend/.env` (template: `backend/.env.example`).

| Variable | Purpose |
| --- | --- |
| `ENVIRONMENT` | `development` (auto-creates a local signing key) or `production` (requires `SECRET_KEY`) |
| `SECRET_KEY` | Token signing key. Required in production. |
| `DATABASE_URL` | `sqlite:///./ankur.db` or `postgresql+psycopg://...` |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Optional bootstrap administrator. Both or neither. |
| `CORS_ORIGINS` | JSON list of allowed browser origins. No wildcard. |
| `RATE_LIMIT_ENABLED`, `TRUST_PROXY_HEADERS` | Abuse protection; enable the proxy flag only behind a trusted proxy |
| `UPLOAD_DIR` | Where signed-in users' photos are stored (mount a volume here) |
| `LOVABLE_API_KEY` | Optional. Enables the AI wording step of the advisor via Lovable's AI gateway. Server-side only. |
| `ADVISOR_MODEL`, `AI_GATEWAY_BASE_URL` | Gateway model id and base URL (defaults in `.env.example`) |
| `ADVISOR_MAX_AI_CALLS_PER_DAY` | Hard daily cap on gateway calls (default 300), so a bug or abuse cannot drain credits |
| `VEGETATION_LOOKBACK_DAYS`, `VEGETATION_CACHE_TTL_SECONDS` | How far back to look for clear Sentinel-2 passes, and how long results are cached |

Frontend: `VITE_API_URL` overrides the default `/api/v1` (only needed when the API is on another origin).

## 3. Production checklist

1. Generate a signing key and set `ENVIRONMENT=production`:
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. Use Postgres (`DATABASE_URL`) and a persistent volume for `UPLOAD_DIR`.
3. Set `ADMIN_EMAIL` and a strong `ADMIN_PASSWORD` once, then remove the password from the environment.
4. Set `CORS_ORIGINS` to your real site origin(s).
5. Serve over HTTPS. Behind a reverse proxy, set `TRUST_PROXY_HEADERS=true` so rate limits apply per client.
6. **Run a single API worker.** Active-model routing and rate-limit counters live in process memory.
7. Fetch the model files: `git lfs pull` (the `.onnx` files are stored in Git LFS).

If an older deployment ever created the published default accounts (`polash@ankur.ag`,
`admin@ankur.ag`), they are disabled automatically on startup while they still use those passwords.

### Docker

```sh
SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))") \
POSTGRES_PASSWORD=choose-a-password \
docker compose up --build -d
```

The compose file requires both variables and does not publish the database port. The Postgres path
is **not covered by the automated tests** (they run on SQLite), so smoke-test it before relying on it.
`database/schema.sql` is a design reference and is not loaded by the API.

### Hosting notes

The API bundles roughly 100 MB of models plus ONNX Runtime and needs a writable disk for SQLite or
uploads. That suits a container host (Render, Fly.io, Railway, Hugging Face Spaces) better than a
serverless function. The static frontend can sit on any CDN. The existing `vercel.json` has not been
verified against Vercel's function size and filesystem limits.

## 4. External services

| Service | Used for | Key? |
| --- | --- | --- |
| Open-Meteo | Weather and climate risks | No |
| Microsoft Planetary Computer (STAC + Data API) | Sentinel-2 NDVI maps | No (anonymous; fine for small scale, request a token for heavy use) |
| Lovable AI gateway | Optional advisor wording | Yes, `LOVABLE_API_KEY` |

The server needs outbound HTTPS to these hosts. If one is unreachable the app says so and falls back
(sample weather, a labelled simulated vegetation illustration, the knowledge-base answer).

**AI gateway status:** the integration follows Lovable's documented base URL, bearer authentication and
OpenAI-style chat messages, and is covered by tests with a mocked gateway. The exact `/chat/completions`
path and JSON behaviour are **not documented by Lovable and have not been exercised against the real
gateway**. After setting the key, ask the advisor one question: if the answer shows an "AI-WRITTEN" badge it
works; if not, `GET /api/v1/advisor/status` and the server log show why (`auth_failed`, `no_credits`, ...),
and answers keep working from the knowledge base meanwhile.

## 5. Tests

```sh
npm test && npm run build
cd backend && python -m pytest tests
```

Backend tests use an in-memory database, a temporary upload directory, a fast password-hash setting
and a configured test administrator, so they never touch your local data.

## 6. Operations

- `GET /api/v1/health` returns 503 when the database is unreachable or no model loaded.
- Photos of signed-in users are deleted when they delete their account. Guest photos are never kept.
- Replace or add models through the admin panel or `POST /api/v1/models/upload` (see MODEL_INTEGRATION.md).

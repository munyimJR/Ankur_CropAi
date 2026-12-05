# Ankur — Deployment & Operations

## 1. Architecture

Ankur ships as **one process**: the FastAPI service also serves the built React app, so a single container is
the whole product (no CORS, no proxy rules, no second host).

```mermaid
flowchart TD
    User["Browser"] -->|"HTTPS"| App
    subgraph Container["One container (single worker)"]
        App["FastAPI: serves the web app and /api/v1"]
        App --> Vision["Crop models, ONNX Runtime CPU"]
        App --> DB[("SQLite or Postgres")]
        App --> Files[("/app/data/uploads: signed-in users' photos only")]
    end
    App --> Weather["Open-Meteo"]
    App --> Sat["Planetary Computer, Sentinel-2"]
    App -.-> Gateway["Lovable AI gateway, optional"]
```

## 2. What has and has not been verified

Be clear about this before you rely on a path.

| Verified here (automated tests plus a live run) | Not verified here |
| --- | --- |
| Web app served by the API process: deep links, 404 rules, path-traversal safety, caching, gzip | `docker build` / `docker run` (no Docker on the development machine) |
| Strict Content-Security-Policy: no violations across landing, crop check, climate (charts), fields (satellite) | The GitHub Actions workflow (written and syntax-checked, never run) |
| Git LFS pointer detection (clear startup error, and the Dockerfile's build-time guard) | Hugging Face Spaces, Render, Fly or any real host |
| Whole backend suite on SQLite, and the frontend suite and build | Postgres (the suite is Postgres-ready; the CI job is untried) |
| Real Open-Meteo and Sentinel-2 calls, and the whole advisor path against a local stand-in gateway | The real Lovable gateway; `vercel.json` |
| Memory: ~235 MB idle, ~345 MB peak under heatmap load (Windows, so Linux will differ a little) | `render.yaml` (parses, but Render has not seen it) |
| `postgres://` and `postgresql://` URLs rewritten to the installed driver; client IP taken from the right end of `X-Forwarded-For` | Render's actual proxy chain (how many hops) |
| Voice screens (listening, interim text, auto-send, read-aloud in `bn-BD`, dialect fallback, no-Bangla-voice message) driven by scripted speech engines; `Permissions-Policy: microphone=(self)` header | A real microphone, real Bangla recognition accuracy, and real Bangla voices on real devices (browser-dependent; the browser vendor's cloud does the recognition) |
| Demo-farmer accounts (isolation, expiry, purge cap, reserved-domain protection, no fabricated scans) and the alert rules, by automated tests | Demo login and the Alerts page against a real deployed host |
| Accuracy-evaluation and knowledge-base-review tools, by automated tests | Real field-photo accuracy (no labelled photos here) and any agronomist sign-off |
| Browser tests (Playwright, local Chrome) of demo farmer, alerts, advisor, crop check and CSP, and axe WCAG A/AA scans of every main screen | The `e2e` CI job on GitHub's runners (written, never run); manual screen-reader and keyboard testing; browsers other than Chrome |

The CI `container` job builds the image and smoke-tests it, which is the quickest way to turn the first
column of "not verified" into "verified": push and read the job.

## 3. Ways to run it

### A. Docker (any container host)

```sh
git lfs pull                         # the .onnx model files are stored in Git LFS
docker build -t ankur .
docker run -p 8000:8000 \
  -e SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))") \
  -v ankur-data:/app/data ankur
```

Open http://localhost:8000. `SECRET_KEY` is required (the image runs with `ENVIRONMENT=production`) and
`/app/data` holds the SQLite file and signed-in users' photos, so mount it as a volume if you want them kept.
Set `PORT` if your host dictates one. The build **fails with a clear message** if the model files are Git LFS
pointer stubs (you forgot `git lfs pull`); the server logs the same problem if it is started that way.

### B. Docker Compose with Postgres

```sh
git lfs pull
SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))") \
POSTGRES_PASSWORD=choose-a-password \
docker compose up --build -d
```

Requires both variables, serves on `127.0.0.1:8000`, and does not publish the database port. Optional:
`ADMIN_EMAIL`, `ADMIN_PASSWORD`, `LOVABLE_API_KEY`.

### C. Hugging Face Spaces (free, suits a demo)

Hugging Face supports Git LFS, which the model files need. This follows HF's Docker Spaces documentation as we
understand it; check it against their current docs, since none of it has been run here.

1. Create a Space with the **Docker** SDK (blank template).
2. Add the Space as a remote and push a branch whose `README.md` starts with the Space metadata:
   ```sh
   git remote add space https://huggingface.co/spaces/<user>/<space>
   git switch -c space
   printf -- '---\ntitle: Ankur\nemoji: 🌱\nsdk: docker\napp_port: 7860\n---\n\n' | cat - README.md > README.tmp && mv README.tmp README.md
   git commit -am "Add Space metadata" && git push space space:main
   ```
3. In the Space settings add a **secret** `SECRET_KEY` (required), and variable `PORT=7860`. Optional secrets:
   `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `LOVABLE_API_KEY`.
4. The image already runs as UID 1000 (what Spaces uses) and writes only under `/app/data`.

Free Spaces have an **ephemeral disk** and sleep when idle. Accounts and signed-in photos are lost on a restart
unless you point `DATABASE_URL` at an external Postgres (for example a free Neon database). Guests are unaffected.
Open the Space a minute before a demo so the models are loaded.

### D. Render

`render.yaml` in the repository root is a Blueprint for one web service built from the root `Dockerfile`. **It has
not been validated by Render**, so preview it first (New → Blueprint → this repo). Use the same repository and
branch as everything else; there is no need for a separate backend repo or branch.

Things to check, because they could not be tested from here:

1. **Git LFS.** The model weights are LFS files. If Render's build does not fetch LFS objects, `docker build` stops
   with "Model files are Git LFS pointers" (deliberately, rather than deploying a broken app). Fallbacks: build the
   image in GitHub Actions and deploy it from a container registry, or download the weights at build time from
   somewhere that is not Git.
2. **Memory.** Measured peak is about 345 MB (idle about 235 MB), so the 512 MB `starter` plan should fit; take
   `standard` (2 GB) for headroom. Set `EXPLAIN_BATCH_SIZE` higher only if you have RAM to spare.
3. **Persistence.** The disk is ephemeral, so create a Render Postgres (or Neon) database and add its connection
   string as `DATABASE_URL` in the dashboard; `postgres://` and `postgresql://` URLs are accepted as given. A paid
   persistent disk is possible (see the comment in `render.yaml`) but Render mounts disks owned by root while the
   image runs as UID 1000, so writes may fail until permissions are sorted out.
4. **Rate limits.** The blueprint trusts one proxy hop. If the limits seem to hit all visitors together, Render has
   more hops than that: raise `TRUSTED_PROXY_HOPS`. If in doubt, set `TRUST_PROXY_HEADERS=false`: it is safe, but all
   traffic then shares one budget.
5. **Sleeping.** Free and low tiers spin down when idle; the first request then waits for the models to load.

`SECRET_KEY` is generated by Render. `ADMIN_EMAIL`, `ADMIN_PASSWORD` and `LOVABLE_API_KEY` are asked for in the
dashboard and can be left blank. `render.yaml` also sets `DEMO_LOGIN_ENABLED=true`, which shows the "Try as demo
farmer" button for judges; delete that entry if this service will hold real farmers' data.

### E. Production-like run without Docker

```sh
npm run build                                   # creates dist/
cd backend
ENVIRONMENT=production SECRET_KEY=<long random string> FRONTEND_DIST=../dist \
  uvicorn app.main:app --port 8000
```

This is exactly what the container does, and it is what the "verified" column above was tested with.

### F. UI and API on different hosts

Build the UI with `VITE_API_URL=https://your-api.example.com/api/v1`, host `dist/` on any static host or CDN, leave
`FRONTEND_DIST` unset on the API, and add the UI's origin to `CORS_ORIGINS`. The existing `vercel.json`
(frontend and backend as two Vercel services) has **not** been verified: the API bundles about 100 MB of models plus
ONNX Runtime and needs a writable disk, which is unlikely to fit a serverless function. Prefer a container host for
the API and, if you like Vercel for the UI, use option F.

## 4. Configuration

Settings come from environment variables or `backend/.env` (template: `backend/.env.example`).

| Variable | Purpose |
| --- | --- |
| `ENVIRONMENT` | `development` (auto-creates a local signing key) or `production` (requires `SECRET_KEY`) |
| `SECRET_KEY` | Token signing key. Required in production. |
| `DATABASE_URL` | `sqlite:///./ankur.db` or a Postgres URL (`postgres://`, `postgresql://` and `postgresql+psycopg://` all work) |
| `FRONTEND_DIST` | Path to a built `dist/`; when set, this process also serves the web app |
| `PORT` | Used by the Docker image's start command (default 8000) |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | Optional bootstrap administrator. Both or neither. |
| `CORS_ORIGINS` | JSON list of allowed browser origins. No wildcard. Only matters when UI and API are on different hosts. |
| `RATE_LIMIT_ENABLED`, `TRUST_PROXY_HEADERS` | Abuse protection; enable the proxy flag only behind a trusted proxy |
| `TRUSTED_PROXY_HOPS` | How many trusted proxies are in front of the app (default 1). The client address is that many entries from the **end** of `X-Forwarded-For`, so a forged header cannot dodge rate limits. |
| `EXPLAIN_BATCH_SIZE` | Forward passes per batch for the heatmap (default 4). Lowers peak memory with no speed cost; 16 peaks about 210 MB higher. |
| `UPLOAD_DIR` | Where signed-in users' photos are stored (mount a volume here) |
| `LOVABLE_API_KEY` | Optional. Enables the AI wording step of the advisor via Lovable's AI gateway. Server-side only. |
| `ADVISOR_MODEL`, `AI_GATEWAY_BASE_URL` | Gateway model id and base URL (defaults in `.env.example`) |
| `ADVISOR_MAX_AI_CALLS_PER_DAY` | Hard daily cap on gateway calls (default 300), so a bug or abuse cannot drain credits |
| `LOW_CONFIDENCE_THRESHOLD` | Top-class probability below which a result is "no confident match" (default 0.60) |
| `VEGETATION_LOOKBACK_DAYS`, `VEGETATION_CACHE_TTL_SECONDS` | How far back to look for clear Sentinel-2 passes, and how long results are cached |
| `DEMO_LOGIN_ENABLED` | Offers the one-click "Try as demo farmer" button (`POST /auth/demo`). Unset means **on in development, off in production**; set `true` on a showcase deployment. Leave it off for a real farmer-facing service. |
| `DEMO_ACCOUNT_TTL_HOURS`, `DEMO_MAX_ACCOUNTS` | Demo accounts are deleted after this many hours (default 24), and the oldest go first once this many exist (default 300). Only farmer-role accounts on the reserved `demo.ankur.invalid` domain are ever purged. |
| `DEMO_LEAVES_DIR` | Folder of leaf photos plus a `manifest.json` (`[{"file": "...", "crop": "..."}]`); defaults to the two credited potato photos shipped in `backend/app/data/demo_leaves/`. Each demo account gets those photos really analysed by the model and saved to the matching field's history (only crops the demo farmer has a field for are useful: rice, potato, mustard). Empty or missing: demo accounts simply have no scans. Check the licence of every photo you add and credit it in `CREDITS.md`. |

Frontend build: `VITE_API_URL` overrides the default `/api/v1` (only for option F).

## 5. Production checklist

1. Set `ENVIRONMENT=production` and a generated `SECRET_KEY`.
2. Persist `/app/data` (or `UPLOAD_DIR`) and use Postgres (`DATABASE_URL`) if accounts must survive redeploys.
3. Set `ADMIN_EMAIL` and a strong `ADMIN_PASSWORD` once, then remove the password from the environment.
4. Serve over HTTPS. Behind a reverse proxy set `TRUST_PROXY_HEADERS=true` and `TRUSTED_PROXY_HOPS` to the number of proxies, so rate limits apply per client.
5. **Run a single API worker.** Active-model routing and rate-limit counters live in process memory.
6. `git lfs pull` before building (the `.onnx` files are stored in Git LFS).

If an older deployment ever created the published default accounts (`polash@ankur.ag`, `admin@ankur.ag`), they
are disabled automatically on startup while they still use those passwords.

## 6. External services

| Service | Used for | Key? |
| --- | --- | --- |
| Open-Meteo | Weather and climate risks | No |
| Microsoft Planetary Computer (STAC + Data API) | Sentinel-2 NDVI maps | No (anonymous; fine for small scale, request a token for heavy use) |
| Lovable AI gateway | Optional advisor wording | Yes, `LOVABLE_API_KEY` |

Plan for roughly 350 MB of RAM at peak (about 235 MB idle) on top of whatever your host reserves.

The server needs outbound HTTPS to these hosts. If one is unreachable the app says so and falls back (sample
weather, a labelled simulated vegetation illustration, the knowledge-base answer). The first satellite request for a
place takes about 5 s; results are cached for 6 hours.

**AI gateway status:** the integration follows Lovable's documented base URL, bearer authentication and OpenAI-style
chat messages, and is covered by tests with a mocked gateway. The exact `/chat/completions` path and JSON behaviour
are **not documented by Lovable and have not been exercised against the real gateway**. After setting the key, ask the
advisor one question: an "AI-WRITTEN" badge means it works; if not, `GET /api/v1/advisor/status` and the server log
show why (`auth_failed`, `no_credits`, ...), and answers keep working from the knowledge base meanwhile.

## 7. Tests and CI

```sh
npm test && npm run build
cd backend && pip install -r requirements-dev.txt && python -m pytest tests
```

Backend tests use an in-memory SQLite database, a temporary upload directory, a fast password-hash setting and a
configured test administrator, so they never touch your data. To run them against a real server instead:

```sh
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost/ankur_test python -m pytest tests
```

**Every table in that database is dropped before and after**, so its name must contain `test` (the suite refuses to
run otherwise).

Browser tests: `npm run build`, then `npm run e2e` (Playwright; see the README for what they cover). They start the
API themselves with a throwaway database.

`.github/workflows/ci.yml` runs the frontend job and the backend (SQLite) job as required checks. The Postgres,
container and browser-test (`e2e`) jobs are marked `continue-on-error` because they have never run; remove that line
once they are green. CI
restores the model files from the Actions cache and only calls `git lfs pull` on a miss, because GitHub's free LFS
bandwidth is small.

## 8. Operations and troubleshooting

- `GET /api/v1/health` returns 503 when the database is unreachable or no model loaded, and lists the loaded models.
- **"Model files are Git LFS pointers"** in the logs or the build: run `git lfs pull` and rebuild or restart.
- **Container exits at start with a `SECRET_KEY` error:** that is intended; set `SECRET_KEY`.
- Signed-in users' photos are deleted when they delete their account. Guest photos are never kept.
- Replace or add models through the admin panel or `POST /api/v1/models/upload` (see MODEL_INTEGRATION.md).

# Ankur — Growing with you.

**A crop-health, field-record and weather companion for smallholder farmers in Bangladesh, in English and Bangla.**
A farmer photographs a leaf and gets a model's read of it, can see *where on the photo the model looked*,
checks real satellite greenness around the field, sees live weather risks and asks a knowledge-base advisor.
The crop-disease models run on our own server (**no paid AI API**), and every screen says whether what you
are looking at is live, simulated or a sample.

![Ankur landing page](docs/img/landing.jpg)

**Judges:** the 4-minute walkthrough, talking points and likely questions are in [docs/DEMO.md](docs/DEMO.md).

## Why it is built this way

Farm-advice apps tend to fail by sounding sure when they should not. Ankur is designed around the opposite:

- **Say "no confident match" instead of guessing.** Low-confidence photos get no disease name, only unconfirmed
  closest matches. Crops with no model get "no AI model yet", never an invented diagnosis.
- **Label every data source.** Green badge = live (model, weather, satellite). Amber badge = sample, simulated or
  rule-based. A "Live / Offline" pill shows whether the server is reachable, and sample data shown during an
  outage says so.
- **Keep the AI in a box.** The optional AI advisor writes only from retrieved passages, lists its sources, and
  cannot state a dose it was not given.
- **Be honest about limits** (see [Known limitations](#known-limitations)).

## What is real and what is sample

| Feature | Status | Notes |
| --- | --- | --- |
| **Crop-disease check** | **Real model** | Rice (bacterial leaf blight, leaf blast) and potato, tomato, maize via a 38-class PlantVillage EfficientNetV2. About 0.3 s end to end on a laptop CPU. Other crops get an explicit "no AI model yet". |
| **"Where the model looked"** | **Real** | An occlusion-sensitivity map: the server hides parts of your photo and measures how much the model's score drops. It shows what the model relied on, not where a disease is. |
| **Satellite vegetation** | **Real imagery** | Sentinel-2 NDVI (10 m) around a field, cloud-masked, last clear passes, via Microsoft Planetary Computer (no account). It is the area around the field's approximate location, not its boundary, and NDVI is greenness, not crop health. |
| **Weather and climate risks** | **Live** | [Open-Meteo](https://open-meteo.com) forecast and 30-day history; risks are computed from the live forecast. Falls back to a labelled sample if unreachable. |
| **Accounts, fields, notes, scan history** | **Real** | JWT auth, per-user data, ownership enforced on every route. Guests can explore sample fields and scan leaves; guest photos are deleted right after analysis. |
| Vegetation illustration | Simulated | Shown only if the satellite service is unreachable or in Demo mode, and labelled "SIMULATED". |
| Yield insights | Illustrative | Fixed baselines and rules of thumb, not a trained forecast. |
| Market prices | Static sample | Hand-entered reference values, shown with their date. Not a live feed. |
| Farm advisor | Grounded retrieval, optional AI wording | A small hand-written knowledge base (10 topics, **not reviewed by an agronomist**). Without a key the best-matching entry is shown as written. With `LOVABLE_API_KEY`, a model phrases the answer from the retrieved passages only; every answer lists its sources, quantities it was not given are rejected, and questions the knowledge base does not cover are declined. |

## A look inside

| Check a crop | Real satellite imagery |
| --- | --- |
| ![Crop check result: no confident match, with closest matches](docs/img/crop-check.jpg) | ![Sentinel-2 NDVI map with five recent passes](docs/img/satellite.jpg) |
| *A photo the model is not sure about gets no diagnosis, only unconfirmed closest matches.* | *Sentinel-2 greenness around the field, five recent clear passes, with attribution and caveats.* |

| Live dashboard | Advisor with sources | On a phone |
| --- | --- | --- |
| ![Dashboard with live weather and Live indicator](docs/img/dashboard.jpg) | ![Advisor answer with its sources listed](docs/img/advisor.jpg) | ![Crop check on a phone-sized screen](docs/img/mobile.jpg) |

## How it works

```mermaid
flowchart LR
    Farmer["Farmer's browser or phone<br/>React app, English and Bangla"] -->|"/api/v1"| API
    subgraph Container["One container"]
        API["FastAPI service"]
        API --> Vision["Crop models<br/>ONNX Runtime, CPU"]
        API --> Explain["Occlusion explanations"]
        API --> KB["Advisor: knowledge base<br/>+ retrieval"]
        API --> DB[("SQLite or Postgres")]
    end
    API -->|"weather"| OM["Open-Meteo"]
    API -->|"NDVI"| PC["Microsoft Planetary Computer<br/>Sentinel-2"]
    KB -.->|"optional wording step"| GW["Lovable AI gateway"]
```

## Stack, and why

| Piece | Choice | Reason |
| --- | --- | --- |
| UI | React 19, Vite, Tailwind 4, Recharts | Fast, typed, small first load (about 190 kB gzip, charts load on demand) |
| API | FastAPI, SQLAlchemy | Typed contracts, automatic docs at `/api/docs`, easy to test |
| Inference | ONNX Runtime on CPU | Self-hosted and free to run: a farmer-facing tool cannot depend on a per-scan API bill |
| Weather | Open-Meteo | Free, open data (CC BY 4.0), no key |
| Satellite | Sentinel-2 via Planetary Computer | Free, open imagery with a cloud-classification band, no account |
| Advisor wording (optional) | Lovable AI gateway | Off unless a key is set; the key never reaches the browser |
| Deploy | One Docker image serving UI and API | One thing to host; no CORS or proxy setup |

## Run it

**Docker (the whole product, one container):**

```sh
git lfs pull                                       # the .onnx models are stored in Git LFS
docker build -t ankur .
docker run -p 8000:8000 -e SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))") ankur
# open http://localhost:8000
```

**Development** (Node 22+, Python 3.11+):

```sh
# 1. Backend  (http://127.0.0.1:8000, API docs at /api/docs)
cd backend
python -m venv .venv && .venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                               # macOS/Linux: cp .env.example .env
uvicorn app.main:app --reload

# 2. Frontend  (http://127.0.0.1:5173, proxies /api to the backend)
cd ..
npm install
npm run dev
```

No setup is needed to explore: guests can browse sample fields, scan leaves, see the heatmap and real
satellite maps (the server needs outbound internet for weather and satellite data). To manage AI models, put
`ADMIN_EMAIL` and `ADMIN_PASSWORD` in `backend/.env` before starting; that account is created as an
administrator. There is **no built-in default admin**. Optional AI advisor: set `LOVABLE_API_KEY` (billed in
Lovable credits, capped by `ADVISOR_MAX_AI_CALLS_PER_DAY`).

Deploying: [DEPLOYMENT.md](DEPLOYMENT.md) covers Docker, Hugging Face Spaces and Render (a `render.yaml` is included, one repo, no
separate backend branch). Peak memory is about 350 MB.

Without the backend the app still works: **Settings → Engine Mode → Offline Demo**, or let it fall back
automatically (a banner then says the data is sample data). Hosting guides: [DEPLOYMENT.md](DEPLOYMENT.md).

## Quality checks

```sh
npm test && npm run build                             # frontend tests, strict TypeScript, production build
cd backend && pip install -r requirements-dev.txt && python -m pytest tests
```

CI (`.github/workflows/ci.yml`) runs the frontend and backend suites on every push. Two further jobs are
**experimental and unproven**: the backend suite on Postgres, and building and smoke-testing the container.
Run the Postgres suite yourself with `TEST_DATABASE_URL=postgresql+psycopg://user:pass@host/ankur_test`.

The backend suite covers authentication, access control, upload validation, rate limits, inference decision
rules, explanations, the advisor's guardrails (with a mocked gateway), the satellite pipeline (with a mocked
provider) and serving the web app. `backend/tests/test_security.py` holds the security regression tests.

## Security and privacy

- Passwords: PBKDF2-HMAC-SHA256, 600k rounds, per-user salt. Roles live in the database only.
- Signing key from `SECRET_KEY`; production refuses to start without one. No default admin, no default key.
- Fields, observations, scans and satellite requests are private to their owner (404 for everyone else).
- Uploads are validated by decoded content and size, and never served publicly. Guest photos are deleted
  right after analysis; signed-in users' photos are removed when they delete their account.
- Login, registration, scanning, explanations, satellite and advisor calls are rate limited.
- The web app is served with a strict Content-Security-Policy (same-origin scripts, no inline scripts).
- The AI advisor cannot invent doses: a quantity with a unit in a model reply must appear in the passages it
  was given, or the reply is discarded for the knowledge-base entry.

## Known limitations

We would rather you hear these from us:

- **Accuracy on real field photos is unmeasured.** The multi-crop model's 99.89% is on the PlantVillage
  validation split (single leaves, plain backgrounds). Treat results as guidance and confirm with an
  agriculture officer (hotline 16123).
- **No "is this a leaf?" check.** The models have no "not a leaf" class. A raised confidence threshold filters most
  non-leaf photos, but not all (a village scene once scored 0.89 as a strawberry disease, flagged only as a crop
  mismatch).
- **The rice model abstains a lot by design** (it ships very high per-class thresholds), and covers only two
  diseases. Jute, wheat, mustard and tea have no model yet.
- **The advisor's knowledge base is small and not agronomist-reviewed**, and some source titles recorded in it have
  not been checked against the publications, so they are shown as unverified references.
- **Satellite maps cover the area around a field's approximate location**, not its boundary; fields are stored at
  district-level precision.
- **Not yet exercised:** the real AI gateway (tested against mocks only), Postgres in production, and the container
  on a real host. See [DEPLOYMENT.md](DEPLOYMENT.md).

## Layout

```
src/                       React app (pages, components, services = typed API client + offline fallbacks)
backend/app/               FastAPI app (routers, services incl. inference, advisor, satellite)
backend/app/data/          advisory_kb.json, the editable bilingual knowledge base
backend/models_weights/    ONNX models (Git LFS) with their labels and calibration
docs/                      DEMO.md (judges' walkthrough) and screenshots
database/schema.sql        design reference only (the API creates its own tables)
```

More: [DEPLOYMENT.md](DEPLOYMENT.md), [MODEL_INTEGRATION.md](MODEL_INTEGRATION.md), [PRODUCT.md](PRODUCT.md).

## Credits

- Photographs: Wikimedia Commons, with attribution in `public/photos/credits.json`, linked from the footer.
- Weather: [Open-Meteo](https://open-meteo.com) (CC BY 4.0).
- Satellite: contains modified Copernicus Sentinel data, processed via Microsoft Planetary Computer.
- Models: see `MODEL_INTEGRATION.md` for each model's source, dataset and licence.

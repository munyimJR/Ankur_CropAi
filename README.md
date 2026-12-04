# Ankur — Growing with you.

Crop-disease checks, field records and weather for farmers in Bangladesh, in English and Bangla.
Built with React + FastAPI and **self-hosted ONNX models. No paid AI API is used.**

## What is real and what is sample

Ankur labels every screen with where its data comes from. This is the honest map:

| Feature | Status | Notes |
| --- | --- | --- |
| **Crop-disease check** | **Real model** | Rice (bacterial leaf blight, leaf blast) and potato, tomato, maize via a 38-class PlantVillage EfficientNetV2. Runs on CPU in ~0.3 s. Other crops get an explicit "no AI model yet", never an invented diagnosis. |
| **Weather and climate risks** | **Live** | [Open-Meteo](https://open-meteo.com) forecast and 30-day history; risks are computed from the live forecast. Falls back to a labelled sample if the service is unreachable. |
| **Accounts, fields, notes, scan history** | **Real** | JWT auth, per-user data, ownership enforced on every route. Guests can explore sample fields and scan leaves; guest photos are deleted right after analysis. |
| Vegetation map | Simulated | Generated from the field id. No satellite pipeline yet. Labelled "SIMULATED". |
| Yield insights | Illustrative | Fixed baselines and rules of thumb, not a trained forecast. |
| Market prices | Static sample | Hand-entered reference values, shown with their date. Not a live feed. |
| Farm advisor | Rule-based | A small hand-written knowledge base with keyword matching. Not an AI chatbot. |

The crop model's headline accuracy (99.89%) is measured on the PlantVillage validation split
(single leaves, plain backgrounds). Accuracy on real field photos is lower and has **not** been
measured here. Treat results as guidance and confirm with an agriculture officer (hotline 16123).

## Quick start

Requires Node 22+, Python 3.11+.

```sh
# 1. Backend  (http://127.0.0.1:8000, docs at /api/docs)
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

No setup is needed to explore: guests can browse sample fields and scan leaves. To manage AI
models, put `ADMIN_EMAIL` and `ADMIN_PASSWORD` in `backend/.env` before starting; that account is
created as an administrator. There is **no built-in default admin**.

Without the backend the app still works: open **Settings → Engine Mode → Offline Demo**, or let it
fall back automatically (a banner then says the data is sample data).

## Checks

```sh
npm test                                              # frontend (vitest)
npm run build                                         # strict TypeScript + production build
cd backend && pip install -r requirements-dev.txt && python -m pytest tests
```

The backend suite covers authentication, access control, upload validation, rate limits, the
inference decision rules and the model registry. See `backend/tests/test_security.py` for the
security regression tests.

## Security model

- Passwords: PBKDF2-HMAC-SHA256, 600k rounds, per-user salt (older hashes upgrade on login).
- Roles live in the database only. Users cannot change their own role.
- The signing key comes from `SECRET_KEY`; production refuses to start without one.
- Field, observation, cycle and scan data is private to its owner (404 for everyone else).
- Uploads are validated by decoded content, size-limited and never served publicly.
- Login, registration and scanning are rate limited; CORS allows listed origins only.

## Layout

```
src/            React app (pages, components, services = typed API client + demo fallbacks)
backend/app/    FastAPI app (routers, services incl. inference, schemas, models)
backend/models_weights/   ONNX models (Git LFS) and their labels/calibration
database/       schema.sql, a design reference (the API creates its own tables)
```

More: [DEPLOYMENT.md](DEPLOYMENT.md), [MODEL_INTEGRATION.md](MODEL_INTEGRATION.md), [PRODUCT.md](PRODUCT.md).

## Photos

Wikimedia Commons images with attribution in `public/photos/credits.json`, linked from the footer.
`scripts/fetch_photos.py` retrieves missing copies.

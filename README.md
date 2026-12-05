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
| **Sample leaves and Recent checks** | **Real model, hand-picked photos** | The crop check offers four sample leaves (Wikimedia Commons, credited) chosen to show how Ankur behaves: a tomato late-blight leaf it is confident about, a potato late-blight leaf it reads as *tomato* late blight and therefore flags as "looks like a different crop", a busy maize field photo and a rice photo where it says "no confident match". They are **not** an accuracy test, and the page says so. A signed-in person sees each field's last checks under *Recent checks*. |
| **"Where the model looked"** | **Real** | An occlusion-sensitivity map: the server hides parts of your photo and measures how much the model's score drops. It shows what the model relied on, not where a disease is. |
| **Satellite vegetation** | **Real imagery** | Sentinel-2 NDVI (10 m) around a field, cloud-masked, last clear passes, via Microsoft Planetary Computer (no account). It is the area around the field's approximate location, not its boundary, and NDVI is greenness, not crop health. |
| **Weather and climate risks** | **Live** | [Open-Meteo](https://open-meteo.com) forecast and 30-day history; risks are computed from the live forecast. Falls back to a labelled sample if unreachable. |
| **Weather alerts** | **Live** | The *Alerts* page turns each field's live forecast risks (heavy rain, heat, fungal-disease conditions, dry spell) into plain alerts that quote the forecast day and amount. It only alerts on moderate or high risk, never invents one, and shows no alerts for a field whose live forecast could not be fetched. Alerts appear while the app is open; there is no push notification, SMS or email. Demo mode shows labelled sample alerts. |
| **Recent activity** | **Real** | The dashboard's feed is the signed-in person's own record, kept by the server and read back through `GET /api/v1/activity`: fields added, leaves checked, notes written, advisor questions asked (the question text is not stored). The latest 100 events are kept. Guests see only what they did on this device. It starts empty: there are no placeholder entries (older versions showed three invented ones; they are no longer shown). A flagged check is listed as "no confident diagnosis", not by its closest name. |
| **Accounts, fields, notes, scan history** | **Real** | JWT auth, per-user data, ownership enforced on every route. Guests can explore sample fields and scan leaves; guest photos are deleted right after analysis. |
| **"Try as demo farmer"** | **Real account, fictional data** | One click makes a throwaway account (`demo-…@demo.ankur.invalid`, a reserved address nobody can register) with three fictional fields, crop cycles and notes, so a judge sees a populated app without signing up. It is deleted when you click *Leave demo* and in any case after 24 hours. Its potato field already holds the crop model's genuine answers on two credited photos (`backend/app/data/demo_leaves/`), listed under *Recent checks* on the crop-check page; scans are only ever produced by really analysing a photo, never fabricated. Off by default in production; `DEMO_LOGIN_ENABLED=true` turns it on. |
| **Voice (Bangla and English)** | **Real, browser-dependent** | Ask the advisor aloud and have the answer read back, using the browser's own speech recognition and speech synthesis (no extra service or key on our side). Recognition needs Chrome, Edge or Safari on https or localhost; Bangla speech needs a Bangla voice installed on the device. The browser sends your audio to its vendor's speech service (Google for Chrome, Microsoft for Edge, Apple for Safari), so we ask once before the first use. Ankur receives only the text. Bangla recognition accuracy is **unmeasured**, and the phrases we test were written by us, not collected from farmers. |
| Vegetation illustration | Simulated | Shown only if the satellite service is unreachable or in Demo mode, and labelled "SIMULATED". |
| Yield insights | Illustrative | Fixed baselines and rules of thumb, not a trained forecast. |
| Market prices | Static sample | Hand-entered reference values, shown with their date. Not a live feed. |
| Farm advisor | Grounded retrieval, optional AI wording | A small hand-written knowledge base (10 topics, **not yet reviewed by an agronomist**; a sign-off tool exists, see below). Without a key the best-matching entry is shown as written. With `LOVABLE_API_KEY`, a model phrases the answer from the retrieved passages only; every answer lists its sources, quantities it was not given are rejected, and questions the knowledge base does not cover are declined. |

## A look inside

Every picture here is a screenshot of the running app, taken by a script (`npm run screenshots`) that signs in as the
one-click demo farmer and uses the real crop models, with the live Open-Meteo forecast and Sentinel-2 imagery of the
day. Nothing is mocked or drawn by hand. The farm, its fields and the person are fictional.

**The demo farmer's dashboard, in English and Bangla**

| English | Bangla |
| --- | --- |
| ![Dashboard: live Open-Meteo weather, a field picker, and a Recent activity feed](docs/img/dashboard.jpg) | ![The same dashboard in Bangla](docs/img/dashboard-bangla.jpg) |
| *Weather is live. "Recent activity" is the server's own record of this account (two model checks and a field being added). The vegetation picture and "Worth a moment" are labelled SIMULATED and DEMO DATA on screen.* | *The same screen in Bangla. The Bangla wording has not been reviewed by a native speaker.* |

**What the crop check does with a photo.** These three are the sample leaves in the app, run through the real model
for this picture. They show how it behaves; five photos are an anecdote, not an accuracy test.

| A confident answer | No confident match | Flagged as a different crop |
| --- | --- | --- |
| ![Tomato late blight, with the model's confidence and next steps](docs/img/result-confident.jpg) | ![No confident match: closest matches shown as not confirmed](docs/img/result-no-match.jpg) | ![Potato photo read as tomato late blight, with a warning that it looks like a different crop](docs/img/result-flagged.jpg) |
| *A clear tomato leaf: a named condition, its confidence, and what to do next.* | *A busy maize field photo: no diagnosis, only unconfirmed closest matches.* | *A potato leaf the model reads as tomato late blight: the answer is shown, with a warning to check the crop.* |

**Sample leaves, recent checks and the advisor**

| Check a crop | Ask the advisor |
| --- | --- |
| ![Crop check page: upload area, four sample leaves, and the potato field's Recent checks](docs/img/crop-check.jpg) | ![Advisor answer from the knowledge base, with Listen, microphone and sources](docs/img/advisor.jpg) |
| *Sample leaves with credited photos, and the field's saved checks, both listed as "no confident diagnosis" because they looked like a different crop.* | *The answer comes from the knowledge base, says it is not yet agronomist-reviewed, lists its sources, and can be read aloud or asked by voice.* |

**Live alerts and real satellite imagery**

| Weather alerts | Satellite view |
| --- | --- |
| ![Alerts page: little rain ahead for three fields, from the live forecast](docs/img/alerts.jpg) | ![Sentinel-2 NDVI map with five recent passes, a legend and attribution](docs/img/satellite.jpg) |
| *Built from each field's live forecast. On the day of this picture the forecast was dry, so the alerts say little rain is ahead; it shows nothing it cannot back with the forecast.* | *Sentinel-2 greenness around a field's approximate location, five recent clear passes, with the caveat that NDVI is greenness, not crop health.* |

**On a phone**

<img src="docs/img/mobile.jpg" alt="Crop check result on a phone-sized screen, with the bottom navigation bar" width="300">

Screenshots go stale, so regenerate them rather than editing them: `npm run build && npm run screenshots` rewrites
`docs/img/` (it needs the backend requirements and internet access for the live weather and satellite data; see
`e2e/screenshots.shots.ts`).

## How it works

![Architecture: phone or laptop, one Ankur container, outside services](docs/img/architecture.svg)

The same picture as a diagram you can edit:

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

**Browser tests and accessibility** (Playwright and axe-core). They start the real API serving the built app
(throwaway database, real crop models, demo farmer on) and drive it in a real browser, with only the weather
forecast mocked so alert tests do not depend on today's weather:

```sh
npm run build                                          # the tests serve dist/
pip install -r backend/requirements.txt                # if you have not already
npm run e2e                                            # uses your installed Chrome; E2E_BROWSER_CHANNEL=msedge for Edge
```

They cover the language toggle, the demo farmer (sign in, leave, account really deleted), alerts (warning,
nothing to flag, forecast unavailable, Bangla digits), the advisor with its sources, a real model run on a photo,
no Content-Security-Policy violations, and axe WCAG 2.0/2.1 A and AA scans of the landing page and every main
screen in English and Bangla. Automated checks find only part of what a screen reader or keyboard user would hit;
we have **not** done manual screen-reader testing. The first axe run found real problems (low-contrast small text,
mismatched labels, an unlabelled file input, a map that nested buttons inside an image); they are fixed and
the scans now pass.

CI (`.github/workflows/ci.yml`) runs the frontend and backend suites on every push. Three further jobs are
**experimental and unproven**: the backend suite on Postgres, building and smoke-testing the container, and the
browser tests. Run the Postgres suite yourself with `TEST_DATABASE_URL=postgresql+psycopg://user:pass@host/ankur_test`.

The backend suite covers authentication, access control, upload validation, rate limits, inference decision
rules, explanations, the advisor's guardrails (with a mocked gateway), the satellite pipeline (with a mocked
provider) and serving the web app. `backend/tests/test_security.py` holds the security regression tests.

## Measuring accuracy and reviewing the advice

Two small tools exist so the honest gaps below can be closed with real people and real photos. Both run from
`backend/` and neither needs the server running.

- **Accuracy on field photos:** `python scripts/evaluate_photos.py --photos <folder> --source "<who took and
  labelled them>"` scores the models on a folder laid out as `<crop>/<label>/<photo>` (or a CSV). It reports how
  often the app answers, how often it abstains, accuracy *when it answers*, wrong-answer rate, false alarms on
  non-leaf photos, per-crop and per-class results, a confusion matrix and 95% confidence intervals, and flags
  any group with fewer than 20 photos as too small to trust. `--source` is required so a number can never be
  quoted without saying where the photos came from. `--list-labels` prints the labels the models can report.
  **No field-photo accuracy has been measured yet**, because no labelled field photos are in this repository.
- **Agronomist sign-off:** `python scripts/kb_review.py status | packet | approve | revoke`. `packet` writes a
  sheet an agronomist can read and mark up. `approve` records the reviewer's name, the date and a fingerprint of
  the exact wording they saw, and the app then shows "reviewed by …" on those answers. If anyone later edits an
  entry's advice, the sign-off lapses by itself, so a review can never vouch for text the reviewer did not read.
  **Nothing has been reviewed yet**; the tool is ready for when someone qualified does it.

## Security and privacy

- Passwords: PBKDF2-HMAC-SHA256, 600k rounds, per-user salt. Roles live in the database only.
- Signing key from `SECRET_KEY`; production refuses to start without one. No default admin, no default key.
- Fields, observations, scans and satellite requests are private to their owner (404 for everyone else).
- Uploads are validated by decoded content and size, and never served publicly. Guest photos are deleted
  right after analysis; signed-in users' photos are removed when they delete their account.
- Login, registration, scanning, explanations, satellite and advisor calls are rate limited.
- The web app is served with a strict Content-Security-Policy (same-origin scripts, no inline scripts) and a
  Permissions-Policy that lets only this site use the microphone (camera, location and payment are off).
- Voice: the microphone starts only after a tap and a one-time consent; Ankur never records or stores audio.
- The AI advisor cannot invent doses: a quantity with a unit in a model reply must appear in the passages it
  was given, or the reply is discarded for the knowledge-base entry.

## Known limitations

We would rather you hear these from us:

- **Accuracy on real field photos is unmeasured.** The multi-crop model's 99.89% is on the PlantVillage
  validation split (single leaves, plain backgrounds). Treat results as guidance and confirm with an
  agriculture officer (hotline 16123). The tool to measure it exists (`backend/scripts/evaluate_photos.py`); it
  needs labelled photos we do not have.
- **A first look at the model on field-style photos is not encouraging for potato.** On the five Commons photos we tried (an anecdote, not a measurement): both tomato late-blight leaves were named correctly and confidently; both potato late-blight leaves were read as *tomato* late blight (the same pathogen on another crop) and flagged by the crop-mismatch guard; one cluttered maize field photo got no confident match. There is no rice disease photo among the samples: we found none under a usable licence (see `docs/DEMO.md`).
- **No "is this a leaf?" check.** The models have no "not a leaf" class. A raised confidence threshold filters most
  non-leaf photos, but not all (a village scene once scored 0.89 as a strawberry disease, flagged only as a crop
  mismatch).
- **The rice model abstains a lot by design** (it ships very high per-class thresholds), and covers only two
  diseases. Jute, wheat, mustard and tea have no model yet.
- **The advisor's knowledge base is small and not agronomist-reviewed**, and some source titles recorded in it have
  not been checked against the publications, so they are shown as unverified references. The sign-off tool is
  built (`backend/scripts/kb_review.py`); the review itself is still to do.
- **Alerts are only as good as the forecast and the thresholds.** They come from Open-Meteo and from rule-of-thumb
  thresholds in `backend/app/services/weather_service.py` that have not been validated against Bangladeshi
  conditions, and they show only while the app is open (no push, SMS or email).
- **Demo accounts are throwaway.** The one-click demo farmer is for showing the app; its data is fictional and is
  deleted after 24 hours.
- **Voice depends on the browser and the device.** Firefox has no speech recognition, so there it is type-only.
  If the device has no Bangla text-to-speech voice, Ankur says so and stays silent rather than reading Bangla with
  an English voice. We have unit-tested the voice logic and exercised the screens with scripted speech engines, but
  have not measured real Bangla recognition accuracy or voice quality across devices.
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
backend/scripts/           evaluate_photos.py (accuracy on labelled photos), kb_review.py (advisor sign-off)
docs/                      DEMO.md (judges' walkthrough), screenshots, img/architecture.svg
database/schema.sql        design reference only (the API creates its own tables)
```

More: [DEPLOYMENT.md](DEPLOYMENT.md), [MODEL_INTEGRATION.md](MODEL_INTEGRATION.md), [PRODUCT.md](PRODUCT.md).

## Credits

- Photographs: Wikimedia Commons, with attribution in `public/photos/credits.json`, linked from the footer. The sample leaves are resized WebP copies of CC0, CC BY 3.0 US and CC BY-SA 4.0 photos by Scot Nelson, Howard F. Schwartz (Bugwood.org), Björn Andersson (SLU) and Chroanch; full credits in `public/photos/credits.html` and `backend/app/data/demo_leaves/CREDITS.md`.
- Weather: [Open-Meteo](https://open-meteo.com) (CC BY 4.0).
- Satellite: contains modified Copernicus Sentinel data, processed via Microsoft Planetary Computer.
- Models: see `MODEL_INTEGRATION.md` for each model's source, dataset and licence.

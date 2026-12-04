# Ankur: demo guide for judges and presenters

A four-minute walkthrough, a pre-flight checklist, honest answers to the questions you will get, and a list of
things not to claim. Everything here is true of the code as shipped; where something is a limit, it says so.

## Before you start (10 minutes ahead)

1. **Start it and check health.** `GET /api/v1/health` should say `"status":"healthy"` and list three models.
   `GET /api/v1/advisor/status` tells you whether the advisor is AI-assisted (`"mode":"ai"`) or knowledge-base only.
2. **Have outbound internet.** Weather and satellite maps come live from the internet. If the venue Wi-Fi is bad, see
   "If something goes wrong".
3. **Warm the caches.** Open *My Fields* once and let the satellite map load (about 5 s the first time, then cached for
   6 hours). Run one scan so the model is warm. On a free Hugging Face Space, open it a minute earlier so it is awake.
4. **Prepare three photos on your desktop** and run them through once, so nothing surprises you:
   - a **clear close-up of a single diseased leaf on a plain background** (potato, tomato or maize). That is the kind
     of image the multi-crop model was trained on, so it is the most likely to give a confident result, but we have
     not tested any particular photo for you: check yours, and keep only one that works;
   - a **blurry, cluttered or non-leaf photo** (to show the "no confident match" behaviour);
   - a **rice leaf**, if you have one.
   Be upfront that you pre-tested your photos. Judges will trust you more, and you can invite them to try their own.
5. **Browser:** full screen, 100% zoom, English first. Know where the language toggle is (top right, "বাংলা").

## The walkthrough (about 4 minutes)

| Time | Do | Say |
| --- | --- | --- |
| 0:00 | **Landing page.** Toggle to Bangla and back. Click *Explore Ankur*. | "Ankur helps smallholder farmers in Bangladesh check a crop, watch a field and plan around the weather, in English and Bangla. The disease models run on our own server, so there is no per-scan AI bill." |
| 0:25 | **Dashboard.** Point at the green *Live* pill, the green *LIVE · OPEN-METEO* badge and the amber badges. | "We label every number's source. Green is live data. Amber is sample or simulated. If the server goes down, the pill says so instead of quietly showing fake data." |
| 0:50 | **Check Crop.** Open the crop dropdown and point at *no AI model yet* beside jute, wheat, mustard, tea. | "We only offer a diagnosis for crops we have a model for. For the rest, it says so." |
| 1:10 | **Upload your clear leaf photo, click *Analyze Crop*.** Read the result: condition, confidence, alternatives, guidance, safety notice. | "A real model ran on our server. Notice it never claims to be a prescription and sends the farmer to an agriculture officer." |
| 1:40 | **Click *Show where the model looked*.** | "This is an occlusion map: we hide parts of the photo and measure how much the model's score drops. It shows what the model relied on, which helps a farmer see whether it looked at the leaf or the background. It does not show where the disease is, and it says that." |
| 2:00 | **Upload the blurry or non-leaf photo.** | "Here the model is not sure, so there is **no diagnosis**, only unconfirmed closest matches. We would rather say 'no confident match' than guess." |
| 2:20 | **My Fields → pick a field → Satellite view.** Click two different dates in the bar chart. | "Real Sentinel-2 imagery, ten-metre pixels, with clouds masked out. This is the area around the field's approximate location, not its boundary, and NDVI is greenness, not health: it is low after harvest. All of that is written on the card." |
| 2:55 | **Farm Advisor.** Ask *How can I save irrigation water?*, open *Sources used*. Then ask something off-topic ("What is the price of Bitcoin?"). Optionally switch to Bangla and ask in Bangla. | "Answers come from a small knowledge base and list their sources. When the question is outside it, the advisor says so instead of improvising." If the header says *AI · grounded in knowledge base*: "A model writes the wording, but only from those passages, and any dose it was not given is rejected." |
| 3:30 | **Trust moment.** Open *Settings* → *Engine Mode* → *Offline Demo* (or turn Wi-Fi off and reload). Point at the pill. | "Without the server, the app still works with clearly labelled sample data." |
| 3:45 | **Close.** | "Next: measure accuracy on real Bangladeshi field photos with extension officers, add a leaf/not-leaf check, and have an agronomist review the knowledge base. The code, tests and the honest limits are in the README." |

## If something goes wrong

| Problem | What to do |
| --- | --- |
| No internet, or satellite is slow | Say: "The satellite service is a free public API; the app tells you when it is unreachable and shows a labelled illustration instead." Move on, or show a field you warmed earlier. |
| Advisor shows *knowledge base* instead of *AI* | Expected unless `LOVABLE_API_KEY` is set. Answers still work and still cite sources; present it as the rule-based mode. |
| Your photo gives *no confident match* | That is the feature. Say so, then use your pre-tested photo. |
| The server is down | Switch to *Offline Demo* in Settings; every screen then shows sample data, labelled as such. |
| Page looks stale after a redeploy | Hard refresh. |

## Questions you will be asked, and honest answers

- **How accurate is it?** The multi-crop model scores 99.89% on the PlantVillage validation split (single leaves,
  plain backgrounds). On real field photos it will be lower and **we have not measured it**; that is the first thing
  we would do with extension officers.
- **Why not just call a large vision model?** Cost per scan, connectivity, privacy and control. A small ONNX model
  runs on a CPU in about 0.3 seconds with no per-call fee. We could add a hosted model later as a second opinion.
- **Is the advisor AI?** It always retrieves from a small hand-written knowledge base and shows its sources. If an AI
  key is configured, a model phrases the answer from those passages only; otherwise the best-matching entry is shown
  as written. Either way it declines questions outside the knowledge base.
- **Who reviewed the advice?** Nobody yet. The knowledge base is a starter set in `backend/app/data/advisory_kb.json`
  (marked `reviewed: false`), written to be edited by an agronomist. Some source titles in it are unverified and are
  labelled that way.
- **What happens to photos?** Guests: analysed and deleted immediately. Signed-in users: kept in their history and
  deleted when they delete their account. The heatmap request processes the photo in memory and stores nothing.
- **Does it work offline or on a weak connection?** The first load is about 190 kB gzipped and heavy screens load on
  demand. Without the server it falls back to labelled sample data. It is not yet an installable offline app.
- **Is the satellite map my field?** No. It is the area (about 1.1 km across) around the field's approximate
  location. Real field boundaries are future work.
- **Why does the sample leaf say "no confident match"?** The rice model is deliberately cautious (very high
  per-class thresholds) and recognises only two diseases. We chose to show that rather than a confident wrong answer.
- **What would break at scale?** One worker holds rate-limit counters and active-model routing in memory; satellite
  results are cached for six hours; inference is CPU-bound. Fine for a pilot, not for a nation. See DEPLOYMENT.md.
- **What are the models trained on, and under what licences?** See `MODEL_INTEGRATION.md`.

## Numbers you can quote (and where they come from)

| Claim | Source |
| --- | --- |
| About 0.3 s per scan (rice, end to end on a laptop CPU); about 0.25 s to explain a rice scan, 1 to 2 s for the multi-crop model | measured during development |
| 38 disease/healthy classes across 14 crop species (multi-crop model); 2 diseases (rice) | `backend/models_weights/`, `MODEL_INTEGRATION.md` |
| 99.89% validation accuracy (multi-crop model) | the model's published PlantVillage validation split; **not** field accuracy |
| Satellite: 10 m pixels, about 1.1 km square, up to 5 recent clear passes, cloud-masked | `backend/app/services/satellite_service.py` |
| No paid AI API in the crop checks | by design; the advisor's AI wording step is optional and off by default |

## Please do not claim

- accuracy on real field photos, or that the models are "validated" for Bangladesh;
- that the advice is agronomist-reviewed;
- that a result is a "diagnosis" (it is guidance);
- that the advisor is AI when the header says rule-based;
- that the satellite map shows the farmer's actual field boundary;
- that yield forecasts or market prices are real (they are labelled illustrative and static).

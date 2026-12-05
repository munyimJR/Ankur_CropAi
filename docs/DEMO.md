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
4. **Use the built-in sample leaves, and try them once.** On *Check Crop* the four sample buttons were each run
   through the real model (so what they do is known), and each says what to expect:
   - **Tomato leaf with late blight:** a confident result, and *Show where the model looked* works. This is your
     "it works" moment;
   - **Potato leaf with late blight:** the model reads it as *tomato* late blight and Ankur warns the photo looks like a
     different crop. This is your "it does not bluff" moment, and an honest one: the model mixes up the same disease on
     two crops;
   - **Maize in the field** and **rice leaves:** "no confident match".
   They were picked to show behaviour, not to measure accuracy, and the page says so; say it too. We found no usable
   rice disease photo, so rice has no confident-result sample. If you have your own photo, pre-test it and say you did.
   Judges will trust you more, and you can invite them to try their own.
5. **Browser:** full screen, 100% zoom, English first. Know where the language toggle is (top right, "বাংলা").
6. **If you will demo voice, test it on the exact machine and browser you will present on.** Use Chrome or Edge, and
   open the app over `https://` or `http://localhost` (the microphone is blocked otherwise). Click the microphone once
   and accept both the in-app notice and the browser's permission prompt now, not on stage. Ask one Bangla question
   and listen to the answer: Bangla speech needs a Bangla text-to-speech voice available to the browser, and which
   browsers and devices have one varies (we could not check this on a range of machines; Edge and Android Chrome are
   the likeliest to offer one, so try those first). Without one, Ankur says so and stays silent, so you would be
   demoing the typed flow. Use headphones or a quiet room, and speak close to the microphone. Voice recognition runs
   in the browser vendor's cloud, so it needs the internet.

7. **Demo farmer (the quickest way in).** On the landing page the *Try as demo farmer* button signs you in to a
   fresh throwaway account with three fictional fields, so the dashboard, fields, alerts and notes are all populated
   with no sign-up. It only shows if the deployment offers it (`GET /api/v1/auth/options` says
   `"demoLogin": true`; on by default in development, and in production only when `DEMO_LOGIN_ENABLED=true`).
   Each click makes a new account, so one presenter's clicks never affect another's. A banner says it is a demo and
   *Leave demo* deletes it. The data is fictional; say so if asked. Demo accounts have no scan history unless demo
   photos were supplied (see `DEMO_LEAVES_DIR` in DEPLOYMENT.md), and we never fake one.
8. **Alerts need the live forecast.** Open *Alerts* once. On a calm-weather day it will rightly say nothing is
   flagged; that is the feature working, not a bug. If you need something to point at, check the forecast
   first: the page lists only moderate and high risks.

## The walkthrough (about 4 minutes)

| Time | Do | Say |
| --- | --- | --- |
| 0:00 | **Landing page.** Toggle to Bangla and back. Click *Try as demo farmer* (or *Explore Ankur* for the sample-data guest view). | "Ankur helps smallholder farmers in Bangladesh check a crop, watch a field and plan around the weather, in English and Bangla. The disease models run on our own server, so there is no per-scan AI bill. This one click made a throwaway farmer with fictional fields." |
| 0:25 | **Dashboard.** Point at the green *Live* pill, the green *LIVE · OPEN-METEO* badge and the amber badges. Under *Recent activity*, the demo farmer's two earlier checks are the server's real record. | "We label every number's source. Green is live data. Amber is sample or simulated. If the server goes down, the pill says so instead of quietly showing fake data." |
| 0:50 | **Check Crop.** Open the crop dropdown and point at *no AI model yet* beside jute, wheat, mustard, tea. | "We only offer a diagnosis for crops we have a model for. For the rest, it says so." |
| 1:10 | **Click the *Tomato leaf with late blight* sample, then *Analyze Crop*.** Read the result: condition, confidence, alternatives, guidance, safety notice. | "A real model ran on our server. Notice it never claims to be a prescription and sends the farmer to an agriculture officer." |
| 1:40 | **Click *Show where the model looked*.** | "This is an occlusion map: we hide parts of the photo and measure how much the model's score drops. It shows what the model relied on, which helps a farmer see whether it looked at the leaf or the background. It does not show where the disease is, and it says that." |
| 2:00 | **Click the *Maize in the field* sample, then *Analyze Crop*.** (Then, if time allows, the potato sample.) | "Here the model is not sure, so there is **no diagnosis**, only unconfirmed closest matches. We would rather say 'no confident match' than guess." For potato: "It sees late blight but on the wrong crop's pattern, and it tells you to check, rather than naming it with confidence." |
| 2:20 | **My Fields → pick a field → Satellite view.** Click two different dates in the bar chart. | "Real Sentinel-2 imagery, ten-metre pixels, with clouds masked out. This is the area around the field's approximate location, not its boundary, and NDVI is greenness, not health: it is low after harvest. All of that is written on the card." |
| 2:55 | **Farm Advisor.** Ask *How can I save irrigation water?*, open *Sources used*. Then ask something off-topic ("What is the price of Bitcoin?"). Optionally switch to Bangla and ask in Bangla. If voice is set up (pre-flight 6): tap the microphone and ask aloud, e.g. *ধান কখন কাটব?*, and let the answer be read back. | "Answers come from a small knowledge base and list their sources. When the question is outside it, the advisor says so instead of improvising." If the header says *AI · grounded in knowledge base*: "A model writes the wording, but only from those passages, and any dose it was not given is rejected." |
| 3:20 | **Alerts.** Open *Alerts*, read one alert (or the "nothing flagged" message) and point at its *Live forecast* label. | "These come from each field's live forecast, only when the risk is moderate or high, and they quote the day and the amount. If a field's forecast could not be fetched, we say so instead of guessing." |
| 3:35 | **Trust moment.** Open *Settings* → *Engine Mode* → *Offline Demo* (or turn Wi-Fi off and reload). Point at the pill. | "Without the server, the app still works with clearly labelled sample data." |
| 3:50 | **Close.** | "Next: measure accuracy on real Bangladeshi field photos with extension officers (the measuring tool is built, we need the photos), add a leaf/not-leaf check, and have an agronomist sign off the knowledge base (that tool is built too). The code, tests and the honest limits are in the README." |

## A 2-minute video (shot list)

For a submission video, cut the walkthrough above down to this. Record at 1080p, browser full screen, English
first, with the demo farmer so nothing needs typing. Read the lines as written; they only claim what the app does.

| Seconds | Shot | Voice-over |
| --- | --- | --- |
| 0:00–0:12 | Landing page, then *Try as demo farmer*. | "Smallholder farmers in Bangladesh often cannot get an expert to look at a sick crop. Ankur is a free, bilingual field companion. The disease models run on our own server, with no per-scan AI bill." |
| 0:12–0:22 | Dashboard: *Live* pill and green and amber badges. | "Every number says where it came from: green is live, amber is sample." |
| 0:22–0:55 | Check Crop: the *Tomato leaf with late blight* sample, *Analyze Crop*, then *Show where the model looked*. | "A real model reads the leaf and shows how sure it is. This map shows what the model relied on, so a farmer can see if it looked at the leaf or the background. It is guidance, not a prescription." |
| 0:55–1:08 | The *Maize in the field* sample: "no confident match". | "When it is not sure, it says so. No diagnosis, only unconfirmed closest matches." |
| 1:08–1:25 | My Fields → satellite view, click two dates. | "Real Sentinel-2 satellite greenness around the field, clouds removed." |
| 1:25–1:40 | Alerts page, then the advisor: ask aloud in Bangla if voice works on your machine, otherwise type. Show *Sources used*. | "Weather alerts come from the live forecast. The advisor answers from a small knowledge base, lists its sources, and declines what it does not cover. Farmers can ask and listen in Bangla." |
| 1:40–2:00 | The architecture picture (`docs/img/architecture.svg`), then the README limitations. | "One container, no paid AI in the crop checks. What is not done yet: accuracy on real field photos is unmeasured, and an agronomist has not reviewed the advice. Both tools are built; we need the photos and the reviewer." |

Do not add claims the shot does not show. If voice does not work on your machine, cut it from the video rather than
faking it.

## If something goes wrong

| Problem | What to do |
| --- | --- |
| No internet, or satellite is slow | Say: "The satellite service is a free public API; the app tells you when it is unreachable and shows a labelled illustration instead." Move on, or show a field you warmed earlier. |
| Advisor shows *knowledge base* instead of *AI* | Expected unless `LOVABLE_API_KEY` is set. Answers still work and still cite sources; present it as the rule-based mode. |
| Your photo gives *no confident match* | That is the feature. Say so, then use your pre-tested photo. |
| The server is down | Switch to *Offline Demo* in Settings; every screen then shows sample data, labelled as such. |
| Page looks stale after a redeploy | Hard refresh. |
| Microphone does nothing, or says it is blocked | Click the lock icon in the address bar, allow the microphone for this site, then tap the microphone again. Or just type the question; typing is always available. |
| Bangla answer is not read aloud | The device has no Bangla voice (Ankur shows a message saying so). Tap *শুনুন* on an English answer instead, or carry on by reading the answer. |
| Speech is misheard | Say it again closer to the microphone, or type it. Bangla recognition accuracy has not been measured. |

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
  labelled that way. `backend/scripts/kb_review.py` records an agronomist's name, date and a fingerprint of the exact
  wording they read; the app then shows who reviewed each answer, and editing the advice cancels the sign-off.
- **Are the alerts real?** They are computed from each field's live Open-Meteo forecast with simple thresholds (heavy
  rain, heat, fungal-disease conditions, dry spell), only at moderate or high risk. They show while the app is open;
  there is no push, SMS or email yet. We have not validated the thresholds against Bangladeshi conditions.
- **Is "Recent activity" real?** Yes. For a signed-in person it is read from the server's record of what they did
  (fields, leaf checks, notes, advisor questions asked, without the question text). A new account sees an empty feed.
  Guests see only their own actions on that device. Nothing is pre-filled except the demo farmer's two checks, which
  are real model runs.
- **Is the demo farmer real?** It is a real account with fictional fields, made with one click and deleted after 24
  hours or when you leave the demo. Nothing in it belongs to a person. Its potato field shows two earlier checks;
  those are the model's genuine output on two credited Wikimedia photos, run when the account is created, not typed in.
- **How does the voice feature work, and where does the audio go?** It uses the browser's built-in speech
  recognition and speech synthesis, so there is no speech service or key of ours. In Chrome the audio goes to Google
  to be turned into text (Edge: Microsoft, Safari: Apple). We say so before first use, and Ankur only receives the
  text and stores no audio. It works in Chrome and Edge but not Firefox, and Bangla speech needs a Bangla voice on
  the device. We have not measured Bangla recognition accuracy.
- **What happens to photos?** Guests: analysed and deleted immediately. Signed-in users: kept in their history and
  deleted when they delete their account. The heatmap request processes the photo in memory and stores nothing.
- **Does it work offline or on a weak connection?** The first load is about 190 kB gzipped and heavy screens load on
  demand. Without the server it falls back to labelled sample data. It is not yet an installable offline app.
- **Is the satellite map my field?** No. It is the area (about 1.1 km across) around the field's approximate
  location. Real field boundaries are future work.
- **Why do some sample leaves say "no confident match" or "different crop"?** Because that is what the real model
  does with them, and we left it that way. The rice model is deliberately cautious (very high per-class thresholds)
  and recognises only two diseases. The multi-crop model reads potato late blight as tomato late blight (same
  pathogen), which the crop-mismatch guard catches. We chose to show these rather than hide them behind photos that
  happen to work. (Five photos is an anecdote, not an accuracy figure.)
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
- that the advice is agronomist-reviewed (until `kb_review.py status` and the app both say so);
- that alerts are validated, or that they reach farmers when the app is closed;
- that a result is a "diagnosis" (it is guidance);
- that the advisor is AI when the header says rule-based;
- that the satellite map shows the farmer's actual field boundary;
- that yield forecasts or market prices are real (they are labelled illustrative and static);
- that voice works on every device, that the audio never leaves the device, or that Bangla voice recognition is
  accurate (it is the browser's, it is cloud-based, and we have not measured it).

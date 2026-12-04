# Ankur — Computer Vision Model Integration & Provenance Guide

This document specifies the pretrained computer vision models, inference runtime, dataset provenance, preprocessing pipelines, and future model replacement procedures for Ankur.

---

## 1. Deployed Model Baseline

Ankur deploys a modular, self-hosted, CPU-optimized **ONNX Runtime** inference engine. No paid commercial AI APIs (OpenAI, Gemini, Anthropic) are used for inference.

### Checkpoint A: Rice Leaf Disease Model (`rice_mobilenetv3`)
- **Model Identifier:** `rice_mobilenetv3`
- **Framework & Format:** ONNX Runtime (`.onnx`)
- **Base Architecture:** MobileNetV3-Large-100
- **Model File Size:** ~16 MB
- **Source Repository:** Hugging Face (`Raiyan465/kom-bish-rice-leaf`)
- **License:** Creative Commons Attribution 4.0 International (CC-BY 4.0)
- **Training Dataset:** 
  - Paddy Doctor Benchmark Dataset (*Paddy Disease Classification*, Kaggle / arXiv:2205.11108)
  - Mendeley Rice Leaf Disease Research Datasets (10.17632/kx9rx8p2mz.1, 10.17632/sjkptpgv79.2, 10.17632/znsxdctwtt.1)
- **Supported Classes:**
  1. `bacterial_leaf_blight` — পাতা পোড়া রোগ (ব্যাকটেরিয়াল লিফ ব্লাইট, *Xanthomonas oryzae*)
  2. `blast` — ব্লাস্ট রোগ (লিফ ব্লাস্ট, *Magnaporthe oryzae*)
  3. `healthy` — সুস্থ পাতা
  4. `other` — অনির্ধারিত বা মিশ্র লক্ষণ
- **Input Dimensions:** `[1, 3, 224, 224]` (NCHW float32)
- **Normalization:** ImageNet standard (Mean: `[0.485, 0.456, 0.406]`, Std: `[0.229, 0.224, 0.225]`)

---

### Checkpoint B: Multi-Crop PlantVillage Model (`plantvillage_mobilenetv2`)
- **Model Identifier:** `plantvillage_mobilenetv2`
- **Framework & Format:** ONNX Runtime INT8 Quantized (`.onnx`)
- **Base Architecture:** MobileNetV2-1.0-224
- **Model File Size:** 2.56 MB (Ultra-lightweight)
- **Source Repository:** Hugging Face (`onnx-community/mobilenet_v2_1.0_224-plant-disease-identification-ONNX`)
- **License:** Apache-2.0
- **Training Dataset:** PlantVillage Benchmark Dataset (38 classes, 54,306 images)
- **Supported Crops & Primary Classes:**
  - **Potato:** Early Blight (*Alternaria solani*), Late Blight (*Phytophthora infestans*), Healthy Potato Foliage
  - **Tomato:** Early Blight, Late Blight, Bacterial Spot, Septoria Leaf Spot, Leaf Mold, Tomato Yellow Leaf Curl Virus (TYLCV), Tomato Mosaic Virus, Healthy Tomato Foliage
  - **Corn / Maize:** Common Rust (*Puccinia sorghi*), Northern Leaf Blight, Gray Leaf Spot, Healthy Foliage
  - **Bell Pepper:** Bacterial Spot, Healthy Foliage
- **Input Dimensions:** `[1, 3, 224, 224]` (NCHW float32)

---

### Checkpoint C: Pretrained EfficientNetV2 PlantVillage Multi-Crop Model (`plantvillage_efficientnetv2`)
- **Model Identifier:** `plantvillage_efficientnetv2`
- **Framework & Format:** ONNX Runtime (`.onnx` with separate `.onnx.data` tensor weights)
- **Model Files:**
  - `efficientnet_v2_s_best.onnx` (1.39 MB graph definition)
  - `efficientnet_v2_s_best.onnx.data` (80.6 MB external tensor weights)
  - `classes.json` (Exact 38-class labels mapping)
- **Base Architecture:** EfficientNetV2-S (21.5 million parameters)
- **Source Repository:** Hugging Face (`BiernyVR/crop-disease-classifier`)
- **Source URL:** https://huggingface.co/BiernyVR/crop-disease-classifier
- **License:** MIT License
- **Training Dataset:** PlantVillage Benchmark Dataset (54,306 color photographs across 38 classes)
- **Reported evaluation metrics (PlantVillage validation split, single leaves on plain backgrounds; real field-photo accuracy is lower and has not been measured):**
  - **Validation Accuracy:** **99.89%**
  - **Macro F1 Score:** **~0.999**
- **Input Dimensions:** `[1, 3, 224, 224]` (NCHW float32)
- **Output Tensor:** `logits: [1, 38]`
- **14 Supported Crop Species (38 Exact Classes):**
  1. **Apple (4 classes):** Apple Scab, Black Rot, Cedar Apple Rust, Healthy
  2. **Blueberry (1 class):** Healthy
  3. **Cherry (2 classes):** Powdery Mildew, Healthy
  4. **Corn / Maize (4 classes):** Gray Leaf Spot (*Cercospora*), Common Rust, Northern Leaf Blight, Healthy
  5. **Grape (4 classes):** Black Rot, Esca (Black Measles), Leaf Blight (*Isariopsis* Leaf Spot), Healthy
  6. **Orange / Citrus (1 class):** Huanglongbing (Citrus Greening)
  7. **Peach (2 classes):** Bacterial Spot, Healthy
  8. **Pepper / Bell / Chili (2 classes):** Bacterial Spot, Healthy
  9. **Potato (3 classes):** Early Blight (*Alternaria solani*), Late Blight (*Phytophthora infestans*), Healthy
  10. **Raspberry (1 class):** Healthy
  11. **Soybean (1 class):** Healthy
  12. **Squash (1 class):** Powdery Mildew
  13. **Strawberry (2 classes):** Leaf Scorch, Healthy
  14. **Tomato (10 classes):** Bacterial Spot, Early Blight, Late Blight, Leaf Mold, Septoria Leaf Spot, Spider Mites (Two-spotted Spider Mite), Target Spot, Tomato Yellow Leaf Curl Virus (TYLCV), Tomato Mosaic Virus, Healthy
- **Crop-Aware Filtering & Safety:**
  - Dynamic routing maps 10 non-rice crops directly to `plantvillage_efficientnetv2`.
  - When a user selects a crop (e.g., Potato), the system scores all 38 classes globally. If the highest predicted class belongs to a different crop with $\ge 60\%$ confidence, a cross-crop mismatch warning is triggered, setting `lowConfidence = True` and advising visual confirmation.
  - If a user uploads an unsupported crop outside the 14 PlantVillage species (e.g. Wheat), the engine reports the nearest visual patterns while safely flagging `lowConfidence = True`.
- **Preserved Rice Model:**
  - `rice_mobilenetv3` remains the dedicated model for rice crops (*Oryza sativa*), retaining specific Bangladeshi disease classes (Bacterial Leaf Blight, Leaf Blast).

---

## 2. Latency

On a development laptop a full `POST /api/v1/crop-scans` (upload, decode, preprocess, inference,
save) takes roughly 0.3 s for the rice model. Measure on your own hardware before quoting numbers.

## 3. Access control

- **Everyone** can view model names, architectures, classes, licences and the benchmark figures,
  and can run a rate-limited test image through a model (`POST /api/v1/models/{id}/test`).
- **Administrators only** can upload (`POST /api/v1/models/upload`), remap crops
  (`POST /api/v1/models/{id}/activate?crop=...`) and delete (`DELETE /api/v1/models/{id}`).
- The role is stored in the database and is not editable through the API. Create the first
  administrator with `ADMIN_EMAIL` / `ADMIN_PASSWORD` in `backend/.env`; there is no default account.
- The three baseline models cannot be deleted or overwritten by an upload.
- Uploads are staged and loaded by ONNX Runtime *before* anything is replaced, so a bad file never
  destroys a working model. Model files are capped at 300 MB.

## 4. Preprocessing, calibration and decision rules

Implemented in `backend/app/services/inference_service.py` (`ModelSession`, `InferenceEngine`).

1. **Validation:** MIME type, an 8 MB cap, and the decoded image format (JPEG, PNG, WebP) are checked;
   a pixel limit guards against decompression bombs. Signed-in users' photos are saved, guests' are
   deleted right after inference.
2. **Orientation and colour:** EXIF rotation is applied (phone photos), then converted to RGB.
3. **Resize and crop:** the short side is resized to `input_size / crop_pct` with the model's
   interpolation, then centre-cropped to `input_size` (rice model: `crop_pct 0.875`, bicubic).
4. **Normalisation:** per-model `mean`/`std` from the model's config (ImageNet values by default).
5. **Temperature scaling:** logits are divided by the model's `temperature` before softmax
   (rice model: `0.6396`, a calibration value shipped in `rice_labels.json`).
6. **Abstention:** a model with calibration values reports a disease only if its probability clears
   the threshold for that class and the margin over the runner-up (`rice_labels.json`: `threshold 0.91`,
   `blast_threshold 0.999`, `blb_threshold 0.955`, `margin 0.2`). The model's own `other` class also
   abstains. These rules were applied from the *names* of the shipped values; if you know the exact
   training-time semantics, adjust `ModelSession.decide`.
7. **What an abstention looks like:** the condition is "No confident match" (no percentage is shown as
   confidence), the closest named candidates are listed as unconfirmed alternatives, and the safety
   notice says no diagnosis is shown.
8. **Other low-confidence cases:** a score under 0.60 (`LOW_CONFIDENCE_THRESHOLD`) for the selected crop is treated as no confident
   match; a confident match to a *different* crop (>= 0.60) is shown but flagged `crop_mismatch`; a crop
   with no model returns `crop_unsupported` without running any model. `lowConfidenceReason` carries the
   reason code.
   Known limit: these models have no "not a leaf" class, so a non-leaf photo can still score high for some
   disease (a village scene scored 0.89 as strawberry leaf scorch, flagged only as `crop_mismatch`). The
   threshold is a blunt guard, not an out-of-distribution detector.
9. **Safety notice:** every result tells the farmer this is not a prescription and to consult an
   authorised Department of Agricultural Extension officer before applying chemicals.

`GET /api/v1/crop-scans/coverage` lists, per crop, whether a model is active and which conditions it
can report. The UI uses it to mark crops "no AI model yet" and to list what the model can recognise.

## 5. "Where the model looked" (occlusion sensitivity)

`POST /api/v1/crop-scans/explain` (image + crop) returns an 8x8 map. The server slides a 2x2-cell,
mean-coloured patch over the model's own input, re-runs the model in batches, and records how much the
score of the explained class drops (`InferenceEngine.explain`). Cells whose cover hurts the score most are
where the model found its evidence. About 49 forward passes: roughly 0.25 s for the rice model and 1 to 2 s
for the multi-crop model on a laptop CPU. The passes run in batches of `EXPLAIN_BATCH_SIZE` (default 4), which is what
sets peak memory: on the multi-crop model batch 16 peaked about 320 MB above idle and batch 4 about 110 MB, with the
same latency, so 4 is the default. Whole-server peak while serving explanations measured 345 MB (it was 557 MB at batch 16).

- It needs only forward passes, so it works with ONNX Runtime. (Grad-CAM would need gradients.)
- It explains the model, not the plant. A warm area means "the model relied on this", not "the disease is here".
- It explains the class that was reported; for a "no confident match" result it explains the closest candidate
  and says so (the UI only offers the map for reported conditions).
- `diffuse: true` means no single area changed the score by 5 points or more; the UI says so instead of
  drawing a misleading hot spot. `cropFraction` tells the client which centred square of the photo the grid covers.
- Photos are processed in memory and never stored.
- Verified with a planted-evidence test (a model whose score depends on one known region) and on the real models
  for shape and speed. It has not been checked on a confidently diagnosed field photo.

## 6. Adding or replacing a model

No code change is needed.

1. Export the checkpoint to ONNX with input `input` `[N,3,224,224]` and output `logits`.
2. Prepare a labels file: `{"classes": ["a", "b", ...]}`, or an `id2label` map, or a plain JSON list.
   Optionally add `temperature`, `mean`, `std`, `crop_pct`, `interpolation` and the calibration keys above.
3. As an administrator, open **AI Models** in the app (or call `POST /api/v1/models/upload`) with the
   `.onnx` file, labels and the crop to activate it for. ONNX Runtime must load it for the upload to succeed.

To change routing later: `POST /api/v1/models/{id}/activate?crop=rice` with an admin token.

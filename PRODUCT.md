# Ankur

## Platform

Web, responsive desktop and mobile.

## Users and purpose

Bangladeshi farmers who want a quick crop-health check, simple field records, local weather and
climate risks, and general farming information in English and Bangla.

## Confirmed brief

Ankur pairs a React front end with a self-hosted FastAPI back end. The crop-disease check runs a
real ONNX model; weather is live from Open-Meteo. Everything that is not real (vegetation map,
yield insights, market prices, the rule-based advisor, alerts) is visibly labelled as simulated or
sample. No paid AI services are required: the one optional AI feature (the advisor's wording step) is off
unless a gateway key is configured, and is boxed in by retrieval, source lists and guardrails. Results are
guidance, never a prescription; every result points to an agriculture officer.

## Brand commitments

Nature × Future. Forest #103C30, lime #C5F279, ivory #F7F8F2, leaf #397D5C, amber #E6A14B. Plus
Jakarta Sans and Hind Siliguri. Real Bangladesh farming photography. Spacious app, clear controls,
18px cards and restrained motion.

## Principles

- Say where data comes from: a green badge means live, an amber badge means sample or simulated.
- Prefer "no confident match" over a confident-sounding guess.
- Never show a diagnosis for a crop the model does not cover.
- English and Bangla are equal citizens.

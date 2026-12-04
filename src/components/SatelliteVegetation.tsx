import { useState } from "react";
import { Satellite } from "lucide-react";
import { useApp, useResource } from "../state";
import { LiveBadge, Vegetation } from "./common";
import { getServiceMode } from "../services/config";
import { getSatelliteVegetation } from "../services/vegetation.service";
import {
  barHeight,
  clearShare,
  COVER_LABEL,
  NDVI_LEGEND_GRADIENT,
  ndviColor,
  shortDate,
  TREND_LABEL,
} from "../lib/ndvi";
import type { Farm } from "../services/types";

/**
 * Real Sentinel-2 vegetation for the area around a field. Never silently substitutes made-up
 * data: if the satellite service is unreachable it says so before showing the clearly-labelled
 * illustration, and when every recent pass was cloudy it says that instead.
 */
export function SatelliteVegetation({ farm }: { farm: Farm }) {
  const { t, lang } = useApp();
  const live = getServiceMode() === "api";
  const res = useResource(
    () => (live ? getSatelliteVegetation(farm) : Promise.resolve(null)),
    [farm.id, farm.lat, farm.lng, live],
  );
  const [picked, setPicked] = useState<string | null>(null);

  if (!live) return <Vegetation farm={farm} />;

  if (res.loading)
    return (
      <div className="sat-card" role="status" aria-live="polite">
        <div className="skeleton">
          <div />
          <div />
        </div>
        <p className="small muted">
          {t(
            "Fetching recent satellite images. This can take a few seconds…",
            "সাম্প্রতিক উপগ্রহ-ছবি আনা হচ্ছে। কয়েক সেকেন্ড লাগতে পারে…",
          )}
        </p>
      </div>
    );

  const data = res.data;
  if (res.error || !data)
    return (
      <>
        <div className="notice-soft" role="alert">
          <Satellite size={18} />
          <p>
            {t(
              "Satellite images couldn't be loaded right now, so this is a simulated illustration, not real imagery.",
              "এখন উপগ্রহ-ছবি আনা যায়নি, তাই এটি নমুনা চিত্র, বাস্তব ছবি নয়।",
            )}{" "}
            <button className="text-button" onClick={res.retry}>
              {t("Try again", "আবার চেষ্টা করুন")}
            </button>
          </p>
        </div>
        <Vegetation farm={farm} />
      </>
    );

  if (data.status === "no_clear_scenes" || !data.snapshots.length)
    return (
      <div className="sat-card">
        <div className="row between">
          <span className="row">
            <Satellite size={18} />
            {t("Satellite view", "উপগ্রহ চিত্র")}
          </span>
          <LiveBadge>{t("SENTINEL-2", "সেন্টিনেল-২")}</LiveBadge>
        </div>
        <p>
          {t(
            "No clear satellite image of this area in the last few weeks. Clouds covered it on every pass. Try again after the next clear day.",
            "গত কয়েক সপ্তাহে এই এলাকার কোনো পরিষ্কার উপগ্রহ-ছবি পাওয়া যায়নি; প্রতিবারই মেঘ ছিল। পরের পরিষ্কার দিনের পর আবার দেখুন।",
          )}
        </p>
      </div>
    );

  const scenes = data.snapshots;
  const current = scenes.find((s) => s.date === picked) ?? scenes[scenes.length - 1]!;
  const n = current.grid.length;
  const cover = COVER_LABEL[current.cover];
  const trend = data.trend === "unknown" ? null : TREND_LABEL[data.trend];

  return (
    <div className="sat-card">
      <div className="row between">
        <span className="row">
          <Satellite size={18} />
          {t("Satellite view", "উপগ্রহ চিত্র")}
        </span>
        <LiveBadge>{t("SENTINEL-2 · REAL IMAGERY", "সেন্টিনেল-২ · বাস্তব ছবি")}</LiveBadge>
      </div>

      <div
        className="sat-map"
        style={{ gridTemplateColumns: `repeat(${n}, 1fr)` }}
        role="img"
        aria-label={t(
          `Satellite greenness map from ${current.date}. Average NDVI ${current.meanIndex.toFixed(2)}, ${cover.en}.`,
          `${current.date} তারিখের উপগ্রহ সবুজতার মানচিত্র। গড় NDVI ${current.meanIndex.toFixed(2)}, ${cover.bn}।`,
        )}
      >
        {current.grid.flat().map((v, i) => (
          <span
            key={i}
            className={v == null ? "masked" : undefined}
            style={v == null ? undefined : { background: ndviColor(v) }}
            title={v == null ? t("Cloud or no data", "মেঘ বা তথ্য নেই") : `NDVI ${v.toFixed(2)}`}
          />
        ))}
      </div>

      <div className="sat-legend" aria-hidden="true">
        <span>{t("bare", "খালি")}</span>
        <i style={{ background: NDVI_LEGEND_GRADIENT }} />
        <span>{t("dense", "ঘন")}</span>
        <span className="sat-masked">
          <b /> {t("cloud / no data", "মেঘ / তথ্য নেই")}
        </span>
      </div>

      <p className="sat-summary">
        <strong>{t(cover.en, cover.bn)}</strong> · NDVI {current.meanIndex.toFixed(2)}
        {trend ? ` · ${t(trend.en, trend.bn)}` : ""}
      </p>
      <p className="small muted">
        {shortDate(current.date, lang)} ·{" "}
        {t(
          `about ${data.areaMeters} m across · ${Math.round(clearShare(current.grid) * 100)}% of the area clear`,
          `প্রায় ${data.areaMeters} মিটার জুড়ে · এলাকার ${Math.round(clearShare(current.grid) * 100)}% পরিষ্কার`,
        )}
      </p>

      {scenes.length > 1 && (
        <div className="sat-trend" role="group" aria-label={t("Recent passes", "সাম্প্রতিক ছবি")}>
          {scenes.map((s) => (
            <button
              key={s.date}
              type="button"
              aria-pressed={s.date === current.date}
              onClick={() => setPicked(s.date)}
              title={`NDVI ${s.meanIndex.toFixed(2)}`}
            >
              <span style={{ height: `${Math.round(barHeight(s.meanIndex) * 100)}%`, background: ndviColor(s.meanIndex) }} />
              <small>{shortDate(s.date, lang)}</small>
            </button>
          ))}
        </div>
      )}

      <p className="small muted">
        {t(
          "Greenness of the area around this field's approximate location, not its exact boundary. NDVI shows how green the ground is, not whether a crop is healthy: low values are normal before planting and after harvest.",
          "ক্ষেতের আনুমানিক অবস্থানের চারপাশের এলাকার সবুজতা, ক্ষেতের সঠিক সীমানা নয়। NDVI দেখায় মাটি কতটা সবুজ, ফসল সুস্থ কিনা তা নয়: রোপণের আগে ও ফসল কাটার পরে কম মান স্বাভাবিক।",
        )}
      </p>
      <p className="small muted">{data.attribution}</p>
    </div>
  );
}

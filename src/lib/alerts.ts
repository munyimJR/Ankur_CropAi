import type {
  ClimateOverview,
  ClimateRisk,
  DailyWeather,
  Farm,
  Lang,
  LocalizedText,
} from "@/services/types";

/**
 * Turns a field's weather overview into plain-language alerts. Nothing here is invented: an alert
 * exists only because the forecast's own risk level for that field is "moderate" or "high", and the
 * numbers quoted are the forecast's. The thresholds therefore live in one place, the server's risk
 * scoring (weather_service.py), and this file only words them.
 */

export interface FarmAlert {
  /** Stable while the same event persists, so "read" survives a refresh but a new event is new. */
  id: string;
  riskId: ClimateRisk["id"];
  farmId: string;
  severity: "watch" | "warning";
  title: LocalizedText;
  body: LocalizedText;
  createdAt: string;
  href: "/app/climate" | "/app/check" | "/app/advisor";
  /** True when the weather behind this alert is sample data (Demo mode), never for a live forecast. */
  isDemo: boolean;
}

const bnNumber = new Intl.NumberFormat("bn-BD", { maximumFractionDigits: 0, useGrouping: false });

/** A whole number written in the reader's own digits (Bangla readers see ৪৫, not 45). */
function num(value: number, lang: Lang): string {
  const rounded = Math.round(value);
  return lang === "bn" ? bnNumber.format(rounded) : String(rounded);
}

/** "YYYY-MM-DD" of a moment on this device's calendar. */
export function isoDay(moment: Date): string {
  const y = moment.getFullYear();
  const m = String(moment.getMonth() + 1).padStart(2, "0");
  const d = String(moment.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** "today", "tomorrow", or "Thursday 4 December", in both languages. */
export function whenLabel(date: string, today: string, lang: Lang): string {
  if (date === today) return lang === "bn" ? "আজ" : "today";
  if (date === addDays(today, 1)) return lang === "bn" ? "আগামীকাল" : "tomorrow";
  const d = new Date(`${date}T12:00:00Z`);
  if (Number.isNaN(d.getTime())) return date;
  return new Intl.DateTimeFormat(lang === "bn" ? "bn-BD" : "en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
    timeZone: "UTC",
  }).format(d);
}

function peak(days: DailyWeather[], by: (d: DailyWeather) => number): DailyWeather | undefined {
  let best: DailyWeather | undefined;
  for (const d of days) if (!best || by(d) > by(best)) best = d;
  return best;
}

/** Both-language text from one builder, so the two never drift apart in structure. */
function both(make: (lang: Lang) => string): LocalizedText {
  return { en: make("en"), bn: make("bn") };
}

const SEVERITY: Record<Exclude<ClimateRisk["level"], "low">, FarmAlert["severity"]> = {
  moderate: "watch",
  high: "warning",
};

/**
 * Alerts for one field. `today` is the reader's calendar day (it only decides whether a peak day is
 * called "today", "tomorrow" or named).
 */
export function alertsForFarm(farm: Farm, climate: ClimateOverview, today: string): FarmAlert[] {
  const out: FarmAlert[] = [];
  const name = (lang: Lang) => (lang === "bn" ? (farm.nameBn ?? farm.name) : farm.name);
  const createdAt = climate.current.updatedAt;
  const base = { farmId: farm.id, createdAt, isDemo: climate.isDemo };

  for (const risk of climate.risks) {
    if (risk.level === "low") continue;
    const severity = SEVERITY[risk.level];
    const strong = risk.level === "high";

    if (risk.id === "heavyRain") {
      const day = peak(climate.forecast, (d) => d.rainMm);
      if (!day) continue;
      const when = (lang: Lang) => whenLabel(day.date, today, lang);
      out.push({
        ...base,
        id: `${farm.id}:heavyRain:${risk.level}:${day.date}`,
        riskId: "heavyRain",
        severity,
        href: "/app/climate",
        title: both((lang) =>
          lang === "bn"
            ? strong
              ? `${when(lang)} ভারী বৃষ্টির আশঙ্কা`
              : `${when(lang)} বৃষ্টি ভারী হতে পারে`
            : strong
              ? `Heavy rain expected ${when(lang)}`
              : `Rain may be heavy ${when(lang)}`,
        ),
        body: both((lang) =>
          lang === "bn"
            ? `${name(lang)}: প্রায় ${num(day.rainMm, lang)} মিমি বৃষ্টির পূর্বাভাস (সম্ভাবনা ${num(day.rainChance, lang)}%)। নালা পরিষ্কার রাখুন এবং বৃষ্টির আগে স্প্রে করবেন না।`
            : `${name(lang)}: about ${num(day.rainMm, lang)} mm forecast (${num(day.rainChance, lang)}% chance). Clear drainage channels and hold off spraying before it rains.`,
        ),
      });
    } else if (risk.id === "heat") {
      const day = peak(climate.forecast, (d) => d.maxC);
      if (!day) continue;
      const when = (lang: Lang) => whenLabel(day.date, today, lang);
      out.push({
        ...base,
        id: `${farm.id}:heat:${risk.level}:${day.date}`,
        riskId: "heat",
        severity,
        href: "/app/climate",
        title: both((lang) =>
          lang === "bn"
            ? `${when(lang)} ${strong ? "প্রচণ্ড গরম" : "গরম পড়বে"}: ${num(day.maxC, lang)}°সে পর্যন্ত`
            : `${strong ? "Very hot" : "Hot weather"} ${when(lang)}: up to ${num(day.maxC, lang)}°C`,
        ),
        body: both((lang) =>
          lang === "bn"
            ? `${name(lang)}: বিকেলে ফসল নেতিয়ে পড়ছে কি না দেখুন। সেচ দিলে ভোর বা সন্ধ্যায় দেওয়া ভালো।`
            : `${name(lang)}: check crops for wilting in the afternoon. If you irrigate, early morning or evening is gentler on the plants.`,
        ),
      });
    } else if (risk.id === "fungal") {
      out.push({
        ...base,
        id: `${farm.id}:fungal:${risk.level}:${today}`,
        riskId: "fungal",
        severity,
        href: "/app/check",
        title: both((lang) =>
          lang === "bn"
            ? "উষ্ণ ও আর্দ্র আবহাওয়ায় ছত্রাকজনিত রোগের ঝুঁকি"
            : "Warm, humid weather favours fungal disease",
        ),
        body: both((lang) =>
          lang === "bn"
            ? `${name(lang)}: এখন আর্দ্রতা ${num(climate.current.humidity, lang)}% ও তাপমাত্রা ${num(climate.current.tempC, lang)}°সে। পাতা দেখুন, দাগ দেখলে 'ফসল যাচাই' ব্যবহার করুন।`
            : `${name(lang)}: humidity is ${num(climate.current.humidity, lang)}% at ${num(climate.current.tempC, lang)}°C right now. Look at the leaves, and use Check Crop if you see spots.`,
        ),
      });
    } else if (risk.id === "dry") {
      const total = climate.forecast.reduce((sum, d) => sum + d.rainMm, 0);
      const days = climate.forecast.length;
      out.push({
        ...base,
        id: `${farm.id}:dry:${risk.level}:${today}`,
        riskId: "dry",
        severity,
        href: "/app/advisor",
        title: both((lang) => (lang === "bn" ? "সামনে বৃষ্টি কম" : "Little rain ahead")),
        body: both((lang) =>
          lang === "bn"
            ? `${name(lang)}: আগামী ${num(days, lang)} দিনে মাত্র ${num(total, lang)} মিমি বৃষ্টির পূর্বাভাস। আগেভাগে সেচের পরিকল্পনা করুন।`
            : `${name(lang)}: only ${num(total, lang)} mm of rain is forecast over the next ${num(days, lang)} days. Plan irrigation ahead.`,
        ),
      });
    }
  }
  return out;
}

const SEVERITY_ORDER: Record<FarmAlert["severity"], number> = { warning: 0, watch: 1 };

/** Most serious first; fields keep the order they were listed in. */
export function sortAlerts(alerts: FarmAlert[]): FarmAlert[] {
  return alerts
    .map((alert, index) => ({ alert, index }))
    .sort((a, b) => SEVERITY_ORDER[a.alert.severity] - SEVERITY_ORDER[b.alert.severity] || a.index - b.index)
    .map(({ alert }) => alert);
}

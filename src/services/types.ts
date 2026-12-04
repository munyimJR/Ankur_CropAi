/**
 * Shared contracts between the UI and the data-service layer.
 * These shapes are intentionally the same ones the future FastAPI backend should return,
 * so swapping demo services for HTTP calls does not touch components.
 */
export type Lang = "en" | "bn";
export type LocalizedText = { en: string; bn: string };

export type CropId =
  "rice" | "potato" | "jute" | "wheat" | "maize" | "mustard" | "tomato" | "tea";
export type SeasonId =
  "aus" | "aman" | "boro" | "rabi" | "kharif1" | "kharif2" | "yearRound";
export type ServiceMode = "demo" | "api";

export interface Farm {
  id: string;
  name: string;
  nameBn?: string | undefined;
  crop: CropId;
  districtId: string;
  lat: number;
  lng: number;
  areaAcres: number;
  plantingDate: string; // ISO yyyy-mm-dd
  createdAt: string;
  notes?: string | undefined;
  sample?: boolean | undefined;
}

export interface NewFarmInput {
  name: string;
  crop: CropId;
  districtId: string;
  areaAcres: number;
  plantingDate: string;
  notes?: string | undefined;
}

export type HealthStatus = "healthy" | "watch" | "stressed";

export interface VegetationSnapshot {
  farmId: string;
  date: string;
  /** Mean vegetation index, 0–1 scale (NDVI-like). Demo values only. */
  meanIndex: number;
  grid: number[][];
  status: HealthStatus;
  cloudCover: number;
  isDemo: boolean;
}

export interface FieldObservation {
  id: string;
  farmId: string;
  date: string;
  kind: "satellite" | "scan" | "note" | "weather" | "task";
  title: LocalizedText;
  detail?: LocalizedText;
}

/** One cloud-masked Sentinel-2 pass over the area around a field (GET /farms/{id}/vegetation). */
export interface SatelliteScene {
  date: string;
  sceneId: string;
  meanIndex: number;
  cover: "dense" | "moderate" | "sparse" | "bare";
  /** Row-major NDVI; null = cloud, shadow, water or no data. */
  grid: (number | null)[][];
  clearFraction: number;
  sceneCloudCover: number;
}

export interface SatelliteVegetation {
  farmId: string;
  status: "ok" | "no_clear_scenes";
  isDemo: boolean;
  source: string;
  attribution: string;
  resolutionMeters: number;
  areaMeters: number;
  center: { lat: number; lng: number };
  bbox: number[];
  trend: "rising" | "falling" | "steady" | "unknown";
  /** Oldest to newest. */
  snapshots: SatelliteScene[];
  note: string;
}

export type WeatherCondition = "sunny" | "partly" | "cloudy" | "rain" | "storm";

export interface CurrentWeather {
  tempC: number;
  feelsLikeC: number;
  humidity: number;
  windKph: number;
  rainMm24h: number;
  condition: WeatherCondition;
  updatedAt: string;
  isDemo: boolean;
}

export interface DailyWeather {
  date: string;
  condition: WeatherCondition;
  maxC: number;
  minC: number;
  rainMm: number;
  rainChance: number;
  humidity: number;
}

export type RiskLevel = "low" | "moderate" | "high";

export interface ClimateRisk {
  id: "heavyRain" | "heat" | "fungal" | "dry";
  level: RiskLevel;
  score: number; // 0–100, demo
}

export interface ClimateOverview {
  farmId: string;
  current: CurrentWeather;
  forecast: DailyWeather[]; // next 7 days
  history: DailyWeather[]; // last 30 days
  risks: ClimateRisk[];
  isDemo: boolean;
  /** e.g. "Open-Meteo Weather API (CC-BY 4.0)" when the data is live. */
  sourceAttribution?: string | undefined;
}

export interface CropCondition {
  id: string;
  name: LocalizedText;
  category:
    | "healthy"
    | "fungal"
    | "bacterial"
    | "viral"
    | "pest"
    | "nutrient"
    | "unknown";
}

/** Why a result carries no confident diagnosis (set by the server). */
export type LowConfidenceReason =
  | "model_other"
  | "below_threshold"
  | "ambiguous"
  | "low_score"
  | "crop_mismatch"
  | "unsupported_crop";

/** Reasons for which the server withholds a named condition. */
export const ABSTAIN_REASONS: readonly LowConfidenceReason[] = [
  "model_other",
  "below_threshold",
  "ambiguous",
  "low_score",
];

/** Occlusion-sensitivity map from POST /crop-scans/explain: where the model found its evidence. */
export interface CropExplanation {
  crop: CropId;
  modelId: string;
  target: CropCondition;
  targetScore: number;
  /** True when `target` is only the closest candidate, not a reported diagnosis. */
  abstained: boolean;
  method: "occlusion";
  gridSize: number;
  /** Row-major, 0..1. 1 = covering this area lowers the model's score the most. */
  grid: number[][];
  peakDrop: number;
  diffuse: boolean;
  /** Fraction of the photo's short side the grid covers (a centred square). */
  cropFraction: number;
}

export interface CropCoverage {
  crop: CropId;
  supported: boolean;
  modelId?: string | null;
  classes: LocalizedText[];
}

export interface CropAnalysisResult {
  id: string;
  crop: CropId;
  condition: CropCondition;
  sampleConfidence: number;
  alternatives: { condition: CropCondition; sampleConfidence: number }[];
  severity: "none" | "mild" | "moderate" | "high" | "unknown";
  guidance: LocalizedText[];
  supportedClasses: LocalizedText[];
  model: {
    name: string;
    version: string;
    mode: ServiceMode;
    license?: string;
    dataset?: string;
  };
  analyzedAt: string;
  isDemo: boolean;
  safetyNotice?: string;
  lowConfidence?: boolean;
  lowConfidenceReason?: LowConfidenceReason | null | undefined;
  /** True when the AI server was unreachable and this sample was generated in the browser. */
  isFallback?: boolean | undefined;
}

export interface YieldPoint {
  label: string;
  value: number; // t/ha
}

export interface YieldOverview {
  crop: CropId;
  season: SeasonId;
  unit: "t/ha";
  history: YieldPoint[];
  expected: { low: number; mid: number; high: number };
  isDemo: boolean;
}

export interface ScenarioInput {
  irrigation: "rainfed" | "supplemental" | "full";
  fertilizer: "late" | "recommended";
  sowingShiftDays: number; // -14..14
}

export interface AdvisorContext {
  farm?: Farm;
  lang: Lang;
}

export interface AdvisorReply {
  id: string;
  topic: string;
  title: string;
  body: string;
  bullets: string[];
  caution: string;
  followUps: string[];
  kind: "general";
  sourceCitations?: string[] | undefined;
  /** False when the knowledge base had no topic for the question. */
  matched?: boolean | undefined;
  /**
   * "ai": written by a model, only from the cited knowledge-base passages.
   * "kb": a knowledge-base entry as written. "local": the offline fallback inside the app.
   */
  mode?: "ai" | "kb" | "local" | undefined;
  /** Why the AI step was not used (no_credits, rate_limited, timeout, ...), if it was expected. */
  aiStatus?: string | null | undefined;
  usedPassages?: string[] | undefined;
}

export interface AdvisorStatus {
  aiEnabled: boolean;
  mode: "ai" | "kb";
  model?: string | null | undefined;
  knowledgeEntries: number;
  reviewed: boolean;
  note: string;
}

export type NotificationKind = "weather" | "crop" | "field" | "system";

export interface AppNotification {
  id: string;
  kind: NotificationKind;
  severity: "info" | "watch" | "warning";
  title: LocalizedText;
  body: LocalizedText;
  createdAt: string;
  href:
    | "/app"
    | "/app/fields"
    | "/app/check"
    | "/app/climate"
    | "/app/yield"
    | "/app/advisor";
  read: boolean;
}

export interface ActivityItem {
  id: string;
  at: string;
  kind: "farm" | "scan" | "note" | "alert" | "advisor";
  text: LocalizedText;
}

export interface Profile {
  name: string;
  phone: string;
  districtId: string;
  areaUnit: "acre" | "bigha";
  weatherAlerts: boolean;
  simulateErrors: boolean;
}

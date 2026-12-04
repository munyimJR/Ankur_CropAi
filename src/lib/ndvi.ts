/** NDVI display helpers shared by the real satellite map and the simulated illustration. */

/** Ground-cover colour for an NDVI value; null (cloud, shadow, water, no data) gets its own look. */
export function ndviColor(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return "#dfe2da";
  if (value < 0.1) return "#d9c9a3"; // bare soil, water edge
  if (value < 0.2) return "#cfc07d";
  if (value < 0.3) return "#bcc269";
  if (value < 0.45) return "#92b250";
  if (value < 0.6) return "#62a046";
  if (value < 0.75) return "#34803e";
  return "#1c5b32";
}

export const NDVI_LEGEND_GRADIENT =
  "linear-gradient(90deg, #d9c9a3, #cfc07d, #bcc269, #92b250, #62a046, #34803e, #1c5b32)";

export type Cover = "dense" | "moderate" | "sparse" | "bare";

export const COVER_LABEL: Record<Cover, { en: string; bn: string }> = {
  dense: { en: "Dense green cover", bn: "ঘন সবুজ আচ্ছাদন" },
  moderate: { en: "Moderate green cover", bn: "মাঝারি সবুজ আচ্ছাদন" },
  sparse: { en: "Sparse cover", bn: "হালকা আচ্ছাদন" },
  bare: { en: "Bare or very sparse", bn: "খালি বা খুবই হালকা" },
};

export const TREND_LABEL: Record<
  "rising" | "falling" | "steady",
  { en: string; bn: string }
> = {
  rising: { en: "Greener than the previous pass", bn: "আগের ছবির চেয়ে বেশি সবুজ" },
  falling: { en: "Less green than the previous pass", bn: "আগের ছবির চেয়ে কম সবুজ" },
  steady: { en: "About the same as the previous pass", bn: "আগের ছবির প্রায় একই" },
};

/** Share of cells that carry a value (the rest are masked). */
export function clearShare(grid: (number | null)[][]): number {
  const cells = grid.flat();
  return cells.length ? cells.filter((v) => v != null).length / cells.length : 0;
}

/** Height (0..1) of a trend bar for a mean NDVI, on a 0..0.8 scale. */
export function barHeight(meanIndex: number): number {
  return Math.min(1, Math.max(0.04, meanIndex / 0.8));
}

export function shortDate(iso: string, lang: "en" | "bn"): string {
  return new Date(iso + "T12:00:00").toLocaleDateString(
    lang === "bn" ? "bn-BD" : "en-GB",
    { day: "numeric", month: "short" },
  );
}

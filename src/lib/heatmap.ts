/**
 * Geometry and colour helpers for the "where the model looked" overlay. Pure functions, so the
 * logic that decides what the farmer sees is unit-tested without a browser or canvas.
 */

export type Region =
  | "top-left" | "top" | "top-right"
  | "left" | "center" | "right"
  | "bottom-left" | "bottom" | "bottom-right";

/** The centred square of the photo that the model actually saw (side = short side × fraction). */
export function cropSquare(width: number, height: number, fraction: number) {
  const side = Math.min(width, height) * Math.min(Math.max(fraction, 0.1), 1);
  return { sx: (width - side) / 2, sy: (height - side) / 2, side };
}

/** Strongest cell of the grid and which ninth of the picture it sits in. Null if nothing stood out. */
export function peakRegion(grid: number[][]): { row: number; col: number; region: Region } | null {
  let best = 0;
  let row = -1;
  let col = -1;
  grid.forEach((r, y) =>
    r.forEach((v, x) => {
      if (v > best) {
        best = v;
        row = y;
        col = x;
      }
    }),
  );
  if (row < 0) return null;
  const rows = grid.length;
  const cols = grid[0]?.length ?? 0;
  const v = Math.min(2, Math.floor((row / rows) * 3));
  const h = Math.min(2, Math.floor((col / cols) * 3));
  const names: Region[][] = [
    ["top-left", "top", "top-right"],
    ["left", "center", "right"],
    ["bottom-left", "bottom", "bottom-right"],
  ];
  return { row, col, region: names[v]![h]! };
}

/** Share of the picture's area where the evidence is concentrated (cells above `threshold`). */
export function hotShare(grid: number[][], threshold = 0.5): number {
  const cells = grid.flat();
  if (!cells.length) return 0;
  return cells.filter((v) => v >= threshold).length / cells.length;
}

/** Warm overlay colour for a 0..1 value; transparent when there is no evidence. */
export function heatRgba(value: number): [number, number, number, number] {
  const v = Math.min(1, Math.max(0, value));
  // yellow (low) to red (high); alpha grows with the value so quiet areas stay clear
  const g = Math.round(220 - 160 * v);
  return [255, g, 30, Math.round(210 * Math.pow(v, 0.85))];
}

export const REGION_LABEL: Record<Region, { en: string; bn: string }> = {
  "top-left": { en: "the top-left", bn: "উপরের বাম দিক" },
  top: { en: "the top", bn: "উপরের দিক" },
  "top-right": { en: "the top-right", bn: "উপরের ডান দিক" },
  left: { en: "the left side", bn: "বাম দিক" },
  center: { en: "the centre", bn: "মাঝখান" },
  right: { en: "the right side", bn: "ডান দিক" },
  "bottom-left": { en: "the bottom-left", bn: "নিচের বাম দিক" },
  bottom: { en: "the bottom", bn: "নিচের দিক" },
  "bottom-right": { en: "the bottom-right", bn: "নিচের ডান দিক" },
};

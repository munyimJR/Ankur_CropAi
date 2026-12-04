import { useEffect, useRef, useState } from "react";
import { useApp } from "../state";
import { cropSquare, heatRgba, hotShare, peakRegion, REGION_LABEL } from "../lib/heatmap";
import type { CropExplanation } from "../services/types";

const SIZE = 320;

/**
 * Draws the part of the photo the model saw with a heat overlay on top. The overlay is built as a
 * tiny grid×grid bitmap and scaled up with smoothing, so it reads as soft areas, not blocks.
 * It describes what the MODEL relied on, never where a disease is.
 */
export function EvidenceMap({
  src,
  explanation,
}: {
  src: string;
  explanation: CropExplanation;
}) {
  const { t, lang } = useApp();
  const canvas = useRef<HTMLCanvasElement>(null);
  const [failed, setFailed] = useState(false);
  const peak = peakRegion(explanation.grid);
  const area = hotShare(explanation.grid);

  useEffect(() => {
    const el = canvas.current;
    if (!el) return;
    const ctx = el.getContext("2d");
    if (!ctx) return;
    const img = new Image();
    let alive = true;
    img.onload = () => {
      if (!alive) return;
      const { sx, sy, side } = cropSquare(
        img.naturalWidth,
        img.naturalHeight,
        explanation.cropFraction,
      );
      ctx.clearRect(0, 0, SIZE, SIZE);
      ctx.imageSmoothingEnabled = true;
      ctx.drawImage(img, sx, sy, side, side, 0, 0, SIZE, SIZE);
      if (explanation.diffuse) return; // nothing stood out: do not paint a misleading hot spot

      const n = explanation.gridSize;
      const small = document.createElement("canvas");
      small.width = n;
      small.height = n;
      const sctx = small.getContext("2d");
      if (!sctx) return;
      const data = sctx.createImageData(n, n);
      explanation.grid.forEach((row, y) =>
        row.forEach((v, x) => {
          const [r, g, b, a] = heatRgba(v);
          const i = (y * n + x) * 4;
          data.data[i] = r;
          data.data[i + 1] = g;
          data.data[i + 2] = b;
          data.data[i + 3] = a;
        }),
      );
      sctx.putImageData(data, 0, 0);
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(small, 0, 0, SIZE, SIZE);
    };
    img.onerror = () => alive && setFailed(true);
    img.src = src;
    return () => {
      alive = false;
    };
  }, [src, explanation]);

  const summary = explanation.diffuse
    ? t(
        "No single area stood out: covering any one spot barely changed the model's score.",
        "কোনো একটি অংশ আলাদা করে ধরা পড়েনি: যেকোনো একটি জায়গা ঢাকলেও মডেলের স্কোর প্রায় বদলায়নি।",
      )
    : peak
      ? t(
          `The model relied most on ${REGION_LABEL[peak.region].en}. Covering the strongest area lowers its score by ${Math.round(explanation.peakDrop * 100)} points.`,
          `মডেল সবচেয়ে বেশি ভর করেছে ${REGION_LABEL[peak.region].bn}-এর ওপর। সবচেয়ে গুরুত্বপূর্ণ অংশ ঢাকলে স্কোর ${Math.round(explanation.peakDrop * 100)} পয়েন্ট কমে।`,
        )
      : "";

  if (failed)
    return (
      <p className="small muted">
        {t("The photo could not be drawn.", "ছবিটি দেখানো যায়নি।")}
      </p>
    );

  return (
    <figure className="evidence-map">
      <canvas
        ref={canvas}
        width={SIZE}
        height={SIZE}
        role="img"
        aria-label={`${t("Where the model looked", "মডেল কোথায় দেখেছে")}. ${summary}`}
      />
      <figcaption>
        <strong>
          {explanation.abstained
            ? t("Closest match: ", "কাছাকাছি মিল: ")
            : t("Explaining: ", "ব্যাখ্যা: ")}
          {explanation.target.name[lang]}
        </strong>
        <p>{summary}</p>
        {!explanation.diffuse && (
          <div className="evidence-legend" aria-hidden="true">
            <span>{t("less", "কম")}</span>
            <i />
            <span>{t("more", "বেশি")}</span>
            <small>
              {t(
                `${Math.round(area * 100)}% of the view mattered most`,
                `ছবির ${Math.round(area * 100)}% অংশ সবচেয়ে গুরুত্বপূর্ণ ছিল`,
              )}
            </small>
          </div>
        )}
        <p className="small muted">
          {t(
            "This shows what the model relied on, not where a disease is. Warm colours mark areas whose removal lowers the model's score.",
            "এটি দেখায় মডেল কীসের ওপর ভর করেছে, রোগ কোথায় আছে তা নয়। গরম রঙ সেই অংশ, যা সরালে মডেলের স্কোর কমে।",
          )}
        </p>
      </figcaption>
    </figure>
  );
}

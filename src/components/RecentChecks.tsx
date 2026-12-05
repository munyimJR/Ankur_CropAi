import { History } from "lucide-react";
import { useApp, useResource } from "../state";
import { CROPS } from "../lib/crops";
import { fetchFarmScans } from "../services/analysis.service";
import { getServiceMode } from "../services/config";
import type { Farm } from "../services/types";

const SHOWN = 5;

/**
 * What the server saved from this field's earlier checks. Shown only to a signed-in person looking at
 * a real field; a result Ankur flagged (no confident match, or a different crop) is listed as "no
 * confident diagnosis" with its reason, never as the closest name alone.
 */
export function RecentChecks({ farm, refreshKey }: { farm: Farm | undefined; refreshKey?: string }) {
  const { t, lang, isAuthenticated } = useApp();
  const eligible = getServiceMode() === "api" && isAuthenticated && !!farm && !farm.sample;
  const scans = useResource(
    () => (eligible && farm ? fetchFarmScans(farm.id) : Promise.resolve([])),
    [eligible, farm?.id, refreshKey],
  );
  const rows = (scans.data ?? []).slice(0, SHOWN);
  if (!eligible || scans.error || rows.length === 0) return null;

  const when = new Intl.DateTimeFormat(lang === "bn" ? "bn-BD" : "en-GB", { day: "numeric", month: "short" });
  const percent = new Intl.NumberFormat(lang === "bn" ? "bn-BD" : "en-GB", { style: "percent", maximumFractionDigits: 0 });
  const field = farm ? (lang === "bn" ? (farm.nameBn ?? farm.name) : farm.name) : "";

  return (
    <section className="panel recent-checks" aria-labelledby="recent-checks-title">
      <h2 id="recent-checks-title">
        <History size={20} />
        {t(`Recent checks: ${field}`, `সাম্প্রতিক যাচাই: ${field}`)}
      </h2>
      <ul>
        {rows.map((scan) => {
          const flagged = !!scan.lowConfidence;
          const crop = CROPS.find((c) => c.id === scan.crop)?.name[lang] ?? scan.crop;
          return (
            <li key={scan.id}>
              <time dateTime={scan.analyzedAt}>{when.format(new Date(scan.analyzedAt))}</time>
              <span>
                <strong>
                  {flagged
                    ? t("No confident diagnosis", "নিশ্চিত রোগনির্ণয় নেই")
                    : `${scan.condition.name[lang]} · ${percent.format(scan.sampleConfidence)}`}
                </strong>
                <small>
                  {crop}
                  {flagged && scan.lowConfidenceReason === "crop_mismatch"
                    ? ` · ${t("looked like a different crop", "অন্য ফসলের মতো দেখাচ্ছিল")}`
                    : ""}
                </small>
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

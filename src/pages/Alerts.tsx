import { Link } from "react-router-dom";
import { ArrowUpRight, Bell, CheckCheck, CloudOff } from "lucide-react";
import { DataBadge, PageHead } from "../components/common";
import { useApp } from "../state";
import { useAlerts } from "../lib/useAlerts";
import * as notifications from "../services/notifications.service";

/** Weather alerts for the person's own fields, worded from the forecast (see lib/alerts.ts). */
export function Alerts() {
  const { t, lang, farms, notify } = useApp();
  const { alerts, result, loading, unreadCount } = useAlerts(farms);
  const sample = result?.source === "sample";
  const checkedAt = result
    ? new Date(result.checkedAt).toLocaleTimeString(lang === "bn" ? "bn-BD" : "en-GB", {
        hour: "2-digit",
        minute: "2-digit",
      })
    : "";
  const noneReachable =
    !!result && result.fieldsChecked > 0 && result.fieldsUnavailable === result.fieldsChecked;

  return (
    <>
      <PageHead
        title={t("Your farm, in the loop.", "আপনার জমির খবর।")}
        description={
          sample
            ? t(
                "Demo mode: these alerts are built from sample weather, not a real forecast.",
                "ডেমো মোড: এই সতর্কতাগুলো নমুনা আবহাওয়া থেকে তৈরি, আসল পূর্বাভাস নয়।",
              )
            : t(
                "Built from the live forecast for your fields. General precautions, not validated advice.",
                "আপনার জমির লাইভ পূর্বাভাস থেকে তৈরি। সাধারণ সতর্কতা, যাচাইকৃত পরামর্শ নয়।",
              )
        }
      >
        <button
          className="btn"
          disabled={unreadCount === 0}
          onClick={() => {
            notifications.markAllRead(alerts.map((a) => a.id));
            notify(t("All alerts marked as read", "সব সতর্কতা পড়া হয়েছে"));
          }}
        >
          <CheckCheck size={18} />
          {t("Mark all read", "সব পড়া হয়েছে")}
        </button>
      </PageHead>

      {loading ? (
        <div className="panel" role="status">
          {t("Checking the forecast for your fields…", "আপনার জমির পূর্বাভাস দেখা হচ্ছে…")}
        </div>
      ) : farms.length === 0 ? (
        <div className="panel" role="status">
          <p>{t("Add a field to get weather alerts for it.", "আবহাওয়ার সতর্কতা পেতে একটি জমি যোগ করুন।")}</p>
          <Link to="/app/fields" className="btn primary">
            {t("Go to My Fields", "আমার জমিতে যান")}
          </Link>
        </div>
      ) : noneReachable ? (
        <div className="panel" role="status">
          <div className="row">
            <CloudOff size={20} />
            <h2>{t("The live forecast can't be reached", "লাইভ পূর্বাভাস পাওয়া যাচ্ছে না")}</h2>
          </div>
          <p>
            {t(
              "So there are no alerts to show. We never make alerts up. Try again in a few minutes.",
              "তাই দেখানোর মতো সতর্কতা নেই। আমরা কখনও বানিয়ে সতর্কতা দিই না। কয়েক মিনিট পর আবার দেখুন।",
            )}
          </p>
        </div>
      ) : alerts.length === 0 ? (
        <div className="panel" role="status">
          <h2>{t("Nothing to flag right now", "এই মুহূর্তে সতর্ক হওয়ার কিছু নেই")}</h2>
          <p>
            {t(
              `No weather risks above low for ${result?.fieldsChecked ?? 0} field(s), checked at ${checkedAt}.`,
              `${result?.fieldsChecked ?? 0}টি জমিতে ঝুঁকি কম, ${checkedAt}-এ দেখা হয়েছে।`,
            )}
          </p>
          {result && result.fieldsUnavailable > 0 && (
            <p className="muted">
              {t(
                `${result.fieldsUnavailable} field(s) could not be checked.`,
                `${result.fieldsUnavailable}টি জমি দেখা যায়নি।`,
              )}
            </p>
          )}
        </div>
      ) : (
        <div className="panel alert-list">
          {alerts.map((n) => (
            <article key={n.id} className={n.read ? "read" : ""}>
              <div className="alert-icon">
                <Bell size={20} />
              </div>
              <div>
                <div className="row">
                  <h3>{n.title[lang]}</h3>
                  <span className={"risk-badge " + (n.severity === "warning" ? "high" : "moderate")}>
                    {n.severity === "warning" ? t("Warning", "সতর্কতা") : t("Watch", "নজরে রাখুন")}
                  </span>
                  <DataBadge
                    isDemo={n.isDemo}
                    live={t("LIVE FORECAST", "লাইভ পূর্বাভাস")}
                    sample={t("SAMPLE WEATHER", "নমুনা আবহাওয়া")}
                  />
                </div>
                <p>{n.body[lang]}</p>
                <div className="row">
                  <Link to={n.href} onClick={() => notifications.markRead(n.id)}>
                    {t("View details", "বিস্তারিত দেখুন")} <ArrowUpRight size={15} />
                  </Link>
                  <button
                    className="text-button"
                    onClick={() => (n.read ? notifications.markUnread(n.id) : notifications.markRead(n.id))}
                  >
                    {n.read ? t("Mark unread", "না-পড়া করুন") : t("Mark read", "পড়া হয়েছে")}
                  </button>
                </div>
              </div>
            </article>
          ))}
          <p className="muted">
            {t(`Checked at ${checkedAt}.`, `${checkedAt}-এ দেখা হয়েছে।`)}
          </p>
        </div>
      )}
    </>
  );
}

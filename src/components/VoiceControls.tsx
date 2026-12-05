import { Mic, Square, Volume2 } from "lucide-react";
import { useApp } from "../state";
import type { VoiceInput, VoiceOutput } from "../lib/useVoice";

/** Microphone button for the question box. */
export function MicButton({
  voice,
  disabled,
  onPress,
}: {
  voice: VoiceInput;
  disabled?: boolean;
  /** Called on a tap while idle (the page decides whether consent is needed first). */
  onPress: () => void;
}) {
  const { t } = useApp();
  const label = voice.listening
    ? t("Stop and send your question", "থামিয়ে প্রশ্ন পাঠান")
    : t("Ask by voice", "কণ্ঠে প্রশ্ন করুন");
  return (
    <button
      type="button"
      className={"mic-btn" + (voice.listening ? " listening" : "")}
      aria-label={label}
      aria-pressed={voice.listening}
      title={label}
      disabled={disabled && !voice.listening}
      onClick={() => (voice.listening ? voice.stop() : onPress())}
    >
      {voice.listening ? <Square size={19} /> : <Mic size={20} />}
    </button>
  );
}

/** One line under the question box: consent, listening state, an error, or a hint. */
export function VoiceNote({
  voice,
  consentPending,
  readsAloud,
  onAccept,
  onDecline,
}: {
  voice: VoiceInput;
  consentPending: boolean;
  /** Whether this device can actually read answers aloud in the app language. */
  readsAloud: boolean;
  onAccept: () => void;
  onDecline: () => void;
}) {
  const { t, lang } = useApp();

  if (consentPending)
    return (
      <div className="voice-consent" role="group" aria-label={t("Before you use your voice", "কণ্ঠ ব্যবহারের আগে")}>
        <p>
          {t(
            "Voice questions use your browser's speech service. In Chrome that means your audio is sent to Google to be turned into text (Edge uses Microsoft, Safari uses Apple). Ankur only receives the text and never stores your voice.",
            "কণ্ঠে প্রশ্নে আপনার ব্রাউজারের কথা-চেনার সেবা ব্যবহার হয়। Chrome-এ আপনার কথা লেখায় রূপান্তরের জন্য Google-এর কাছে যায় (Edge-এ Microsoft, Safari-তে Apple)। অঙ্কুর শুধু লেখাটুকু পায়, আপনার কণ্ঠ কখনও রাখে না।",
          )}
        </p>
        <div className="row">
          <button type="button" className="btn primary" onClick={onAccept}>
            {t("OK, use the microphone", "ঠিক আছে, মাইক্রোফোন চালু করুন")}
          </button>
          <button type="button" className="text-button" onClick={onDecline}>
            {t("Not now", "এখন নয়")}
          </button>
        </div>
      </div>
    );

  if (voice.listening)
    return (
      <p className="voice-note listening-note" role="status" aria-live="polite">
        <span className="pulse-dot" aria-hidden="true" />
        {t("Listening… speak your question", "শুনছি… আপনার প্রশ্ন বলুন")}{" "}
        <button type="button" className="text-button" onClick={voice.cancel}>
          {t("Cancel", "বাতিল")}
        </button>
      </p>
    );

  if (voice.error)
    return (
      <p className="voice-note error-text" role="alert">
        {t(voice.error.en, voice.error.bn)}{" "}
        <button type="button" className="text-button" onClick={voice.clearError}>
          {t("Dismiss", "বন্ধ করুন")}
        </button>
      </p>
    );

  if (voice.status === "unsupported" || voice.status === "insecure")
    return (
      <p className="voice-note muted" role="status">
        {voice.status === "insecure"
          ? t("Voice input needs a secure (https) connection.", "কণ্ঠে প্রশ্ন করতে নিরাপদ (https) সংযোগ লাগে।")
          : t(
              "Voice input works in Chrome and Edge. In this browser, please type your question.",
              "কণ্ঠে প্রশ্ন Chrome ও Edge-এ কাজ করে। এই ব্রাউজারে প্রশ্নটি লিখুন।",
            )}
      </p>
    );

  return (
    <p className="voice-note muted" role="status">
      {lang === "bn"
        ? "মাইক্রোফোনে চাপ দিয়ে বাংলায় প্রশ্ন করুন।" + (readsAloud ? " উত্তর পড়েও শোনানো হবে।" : "")
        : "Tap the microphone and ask in English. Switch to বাংলা to ask in Bangla."}
    </p>
  );
}

/** "Listen" / "Stop" button on an advisor answer. Hidden when the browser cannot speak at all. */
export function ListenButton({
  id,
  text,
  voice,
}: {
  id: string;
  text: string;
  voice: VoiceOutput;
}) {
  const { t } = useApp();
  if (voice.status === "unsupported") return null;
  const speaking = voice.speakingId === id;
  return (
    <button
      type="button"
      className={"listen-btn" + (speaking ? " speaking" : "")}
      aria-pressed={speaking}
      onClick={() => (speaking ? voice.stop() : voice.speak(id, text))}
    >
      {speaking ? <Square size={15} /> : <Volume2 size={16} />}
      {speaking ? t("Stop", "থামান") : t("Listen", "শুনুন")}
    </button>
  );
}

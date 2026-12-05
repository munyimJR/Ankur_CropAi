import { useCallback, useEffect, useRef, useState } from "react";
import { z } from "zod";
import {
  Recognizer,
  Speaker,
  browserSpeechEnv,
  describeOutputProblem,
  describeSpeechError,
  inputStatus,
  outputStatus,
  type InputStatus,
  type OutputStatus,
} from "./speech";
import { readStored, writeStored } from "./storage";
import type { Lang, LocalizedText } from "@/services/types";

/**
 * React wrappers around the speech engine in speech.ts. The browser's speech objects are read when
 * needed (not captured at import), so they can be swapped in tests and in late-loading browsers.
 */

export interface VoiceInput {
  status: InputStatus;
  listening: boolean;
  /** Everything heard so far in this session (updates while the person is still speaking). */
  interim: string;
  error: LocalizedText | null;
  start: () => void;
  /** Finish now and deliver what was heard. */
  stop: () => void;
  /** Throw away what was heard. */
  cancel: () => void;
  clearError: () => void;
}

/** Listen for one spoken question. `onFinal` receives the recognised text. */
export function useVoiceInput(lang: Lang, onFinal: (text: string) => void): VoiceInput {
  const [status, setStatus] = useState<InputStatus>(() => inputStatus(browserSpeechEnv()));
  const [listening, setListening] = useState(false);
  const [interim, setInterim] = useState("");
  const [error, setError] = useState<LocalizedText | null>(null);
  const recognizer = useRef<Recognizer | null>(null);
  const finalHandler = useRef(onFinal);
  finalHandler.current = onFinal;

  // Leaving the page, or switching language, ends any listening in progress.
  useEffect(() => () => recognizer.current?.abort(), [lang]);

  const start = useCallback(() => {
    const env = browserSpeechEnv();
    setStatus(inputStatus(env));
    setError(null);
    setInterim("");
    const rec = new Recognizer(env, lang, {
      onInterim: setInterim,
      onFinal: (text) => finalHandler.current(text),
      onError: (code) => setError(describeSpeechError(code)),
      onEnd: () => {
        setListening(false);
        setInterim("");
      },
    });
    recognizer.current = rec;
    if (rec.start()) setListening(true);
  }, [lang]);

  const stop = useCallback(() => recognizer.current?.stop(), []);
  const cancel = useCallback(() => recognizer.current?.abort(), []);
  const clearError = useCallback(() => setError(null), []);
  return { status, listening, interim, error, start, stop, cancel, clearError };
}

export interface VoiceOutput {
  status: OutputStatus;
  /** Id of the answer currently being read, if any. */
  speakingId: string | null;
  error: LocalizedText | null;
  speak: (id: string, text: string) => void;
  stop: () => void;
  clearError: () => void;
}

/** Read answers aloud in the app language. */
export function useVoiceOutput(lang: Lang): VoiceOutput {
  const [status, setStatus] = useState<OutputStatus>(() => outputStatus(browserSpeechEnv(), lang));
  const [speakingId, setSpeakingId] = useState<string | null>(null);
  const [error, setError] = useState<LocalizedText | null>(null);
  const speaker = useRef<Speaker | null>(null);

  // Most browsers load their voice list asynchronously, so keep the status current.
  useEffect(() => {
    const synth = browserSpeechEnv().speechSynthesis;
    const refresh = () => setStatus(outputStatus(browserSpeechEnv(), lang));
    refresh();
    synth?.addEventListener?.("voiceschanged", refresh);
    return () => synth?.removeEventListener?.("voiceschanged", refresh);
  }, [lang]);

  // Leaving the page, or switching language, silences whatever is playing.
  useEffect(
    () => () => {
      speaker.current?.stop();
    },
    [lang],
  );

  const speak = useCallback(
    (id: string, text: string) => {
      speaker.current ??= new Speaker(() => browserSpeechEnv());
      setError(null);
      const result = speaker.current.speak(text, lang, {
        onEnd: () => setSpeakingId((current) => (current === id ? null : current)),
        onError: () => setError(describeOutputProblem("failed", lang)),
      });
      if (result === "started") setSpeakingId(id);
      else if (result === "no-voice" || result === "unsupported") {
        setStatus(result);
        setError(describeOutputProblem(result, lang));
      }
    },
    [lang],
  );

  const stop = useCallback(() => speaker.current?.stop(), []);
  const clearError = useCallback(() => setError(null), []);
  return { status, speakingId, error, speak, stop, clearError };
}

const consentSchema = z.boolean();

/**
 * Whether the person has accepted that their browser's speech service will hear them. Asked once,
 * remembered on this device, and revocable by clearing site data.
 */
export function useVoiceConsent() {
  const [granted, setGranted] = useState(() => readStored("voiceConsent", consentSchema, false));
  const grant = useCallback(() => {
    writeStored("voiceConsent", true);
    setGranted(true);
  }, []);
  return { granted, grant };
}

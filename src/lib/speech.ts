import type { AdvisorReply, Lang, LocalizedText } from "@/services/types";

/**
 * Voice input and output on top of the browser's Web Speech API.
 *
 * Everything here takes the browser's speech objects as an argument (SpeechEnv) instead of reaching
 * for globals, so each behaviour can be tested with fakes. Nothing in this file can be verified
 * against a real microphone or a real Bangla voice without a real browser: support, accuracy and voice
 * quality vary by browser, operating system and installed voices.
 *
 * Privacy: browsers do speech-to-text in the cloud (Chrome sends audio to Google, Edge to Microsoft,
 * Safari to Apple). Ankur only ever receives the resulting text, never the audio.
 */

// ---- the small slice of the Web Speech API we use (lib.dom has no recognition types) ----------
export interface RecognitionResultLike {
  readonly isFinal: boolean;
  readonly length: number;
  readonly [index: number]: { readonly transcript: string };
}
export interface RecognitionEventLike {
  readonly resultIndex: number;
  readonly results: { readonly length: number; readonly [index: number]: RecognitionResultLike };
}
export interface RecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((e: RecognitionEventLike) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
export type RecognitionCtor = new () => RecognitionLike;

export interface VoiceLike {
  readonly lang: string;
  readonly name: string;
  readonly localService?: boolean;
  readonly default?: boolean;
}
export interface UtteranceLike {
  text: string;
  lang: string;
  voice: VoiceLike | null;
  rate: number;
  onend: (() => void) | null;
  onerror: ((e: { error?: string }) => void) | null;
}
export interface SynthLike {
  getVoices(): VoiceLike[];
  speak(u: UtteranceLike): void;
  cancel(): void;
  addEventListener?(type: "voiceschanged", listener: () => void): void;
  removeEventListener?(type: "voiceschanged", listener: () => void): void;
}

export interface SpeechEnv {
  SpeechRecognition?: RecognitionCtor | undefined;
  speechSynthesis?: SynthLike | undefined;
  makeUtterance?: ((text: string) => UtteranceLike) | undefined;
  /** Microphone access needs https or localhost. */
  secure: boolean;
}

/** Build the environment from a real window. Read lazily so tests and late-loaded polyfills work. */
export function browserSpeechEnv(win: Window & typeof globalThis = window): SpeechEnv {
  const w = win as unknown as {
    SpeechRecognition?: RecognitionCtor;
    webkitSpeechRecognition?: RecognitionCtor;
    speechSynthesis?: SynthLike;
    SpeechSynthesisUtterance?: new (text: string) => UtteranceLike;
    isSecureContext?: boolean;
  };
  const Utterance = w.SpeechSynthesisUtterance;
  return {
    SpeechRecognition: w.SpeechRecognition ?? w.webkitSpeechRecognition,
    speechSynthesis: w.speechSynthesis,
    makeUtterance: Utterance ? (text) => new Utterance(text) : undefined,
    secure: w.isSecureContext !== false,
  };
}

// ---- languages ---------------------------------------------------------------------------------
/** Recognition languages to try in order. Some engines know bn-IN but not bn-BD. */
export function speechLanguages(lang: Lang): string[] {
  return lang === "bn" ? ["bn-BD", "bn-IN"] : ["en-US"];
}

export type InputStatus = "ready" | "unsupported" | "insecure";
export function inputStatus(env: SpeechEnv): InputStatus {
  if (!env.SpeechRecognition) return "unsupported";
  if (!env.secure) return "insecure";
  return "ready";
}

const SPEECH_ERRORS: Record<string, LocalizedText | null> = {
  unsupported: {
    en: "Voice input isn't available in this browser. Try Chrome or Edge, or type your question.",
    bn: "এই ব্রাউজারে কণ্ঠে প্রশ্ন করা যাচ্ছে না। Chrome বা Edge ব্যবহার করুন, অথবা প্রশ্নটি লিখুন।",
  },
  insecure: {
    en: "Voice input needs a secure (https) connection.",
    bn: "কণ্ঠে প্রশ্ন করতে নিরাপদ (https) সংযোগ লাগে।",
  },
  "not-allowed": {
    en: "Microphone access is blocked. Allow the microphone for this site in your browser, then try again.",
    bn: "মাইক্রোফোনের অনুমতি বন্ধ আছে। ব্রাউজারে এই সাইটের জন্য মাইক্রোফোন চালু করে আবার চেষ্টা করুন।",
  },
  "service-not-allowed": {
    en: "Microphone access is blocked. Allow the microphone for this site in your browser, then try again.",
    bn: "মাইক্রোফোনের অনুমতি বন্ধ আছে। ব্রাউজারে এই সাইটের জন্য মাইক্রোফোন চালু করে আবার চেষ্টা করুন।",
  },
  "no-speech": {
    en: "I didn't hear anything. Tap the microphone and speak a little closer.",
    bn: "কিছু শুনতে পাইনি। মাইক্রোফোনে চাপ দিয়ে আরেকটু কাছ থেকে বলুন।",
  },
  "audio-capture": {
    en: "No microphone was found. Check that one is connected.",
    bn: "কোনো মাইক্রোফোন পাওয়া যায়নি। মাইক্রোফোন লাগানো আছে কিনা দেখুন।",
  },
  network: {
    en: "The browser's speech service couldn't be reached. Check your connection, or type your question.",
    bn: "ব্রাউজারের কণ্ঠ-চেনার সেবায় সংযোগ হয়নি। ইন্টারনেট দেখুন, অথবা প্রশ্নটি লিখুন।",
  },
  "language-not-supported": {
    en: "This browser can't recognise speech in this language. Try Chrome or Edge, or type your question.",
    bn: "এই ব্রাউজার এই ভাষার কথা চিনতে পারে না। Chrome বা Edge ব্যবহার করুন, অথবা প্রশ্নটি লিখুন।",
  },
  // The user (or another tab) stopped listening: nothing to tell them.
  aborted: null,
};

/** A message for a speech error code, or null when the user needs no message. */
export function describeSpeechError(code: string): LocalizedText | null {
  if (code in SPEECH_ERRORS) return SPEECH_ERRORS[code] ?? null;
  return {
    en: "Voice input stopped unexpectedly. You can type your question instead.",
    bn: "কণ্ঠে প্রশ্ন নেওয়া হঠাৎ বন্ধ হয়ে গেছে। আপনি প্রশ্নটি লিখতে পারেন।",
  };
}

// ---- voice input -------------------------------------------------------------------------------
export interface RecognizerHandlers {
  /** Everything heard so far in this session, updated as the engine refines it. */
  onInterim(text: string): void;
  /** Called once with the final text when the session ends normally. */
  onFinal(text: string): void;
  onError(code: string): void;
  /** Always called when a session is over (after onFinal/onError, or after abort). */
  onEnd(): void;
}

const tidy = (s: string) => s.replace(/\s+/g, " ").trim();

/** One listening session at a time. A fresh engine is created per session (engines misbehave when reused). */
export class Recognizer {
  private rec: RecognitionLike | null = null;
  private session = 0;

  constructor(
    private readonly env: SpeechEnv,
    private readonly lang: Lang,
    private readonly handlers: RecognizerHandlers,
  ) {}

  get listening(): boolean {
    return this.rec !== null;
  }

  /** Start listening. Returns false (after reporting why) if it could not start. */
  start(): boolean {
    if (this.rec) return false;
    const status = inputStatus(this.env);
    if (status !== "ready") {
      this.handlers.onError(status);
      this.handlers.onEnd();
      return false;
    }
    this.begin(0);
    return true;
  }

  private begin(languageIndex: number): void {
    const Ctor = this.env.SpeechRecognition!;
    const languages = speechLanguages(this.lang);
    const id = ++this.session;
    const rec = new Ctor();
    this.rec = rec;
    rec.lang = languages[languageIndex]!;
    rec.continuous = false;
    rec.interimResults = true;
    rec.maxAlternatives = 1;

    let finalText = "";
    let latestText = "";
    let failed = false;
    let retryWithNextLanguage = false;
    const current = () => id === this.session;

    rec.onresult = (e) => {
      if (!current()) return;
      let finals = "";
      let all = "";
      for (let i = 0; i < e.results.length; i++) {
        const result = e.results[i]!;
        const piece = result[0]?.transcript ?? "";
        all += " " + piece;
        if (result.isFinal) finals += " " + piece;
      }
      finalText = tidy(finals);
      latestText = tidy(all);
      this.handlers.onInterim(latestText);
    };

    rec.onerror = (e) => {
      if (!current()) return;
      if (e.error === "language-not-supported" && languageIndex + 1 < languages.length) {
        retryWithNextLanguage = true; // try the next dialect when this session ends
        return;
      }
      failed = true;
      this.handlers.onError(e.error);
    };

    rec.onend = () => {
      if (!current()) return;
      if (retryWithNextLanguage) {
        this.begin(languageIndex + 1);
        return;
      }
      this.rec = null;
      if (!failed) {
        // If the user pressed stop mid-sentence, the engine may only have an interim result.
        const text = finalText || latestText;
        if (text) this.handlers.onFinal(text);
        else this.handlers.onError("no-speech");
      }
      this.handlers.onEnd();
    };

    try {
      rec.start();
    } catch {
      this.session++;
      this.rec = null;
      this.handlers.onError("start-failed");
      this.handlers.onEnd();
    }
  }

  /** Finish now: the engine delivers whatever it has heard, then the session ends normally. */
  stop(): void {
    this.rec?.stop();
  }

  /** Discard: nothing is delivered. */
  abort(): void {
    const rec = this.rec;
    if (!rec) return;
    this.session++; // events from this session are ignored from now on
    this.rec = null;
    try {
      rec.abort();
    } catch {
      /* already stopped */
    }
    this.handlers.onEnd();
  }
}

// ---- voice output ------------------------------------------------------------------------------
const norm = (l: string) => l.replace("_", "-").toLowerCase();

/**
 * Best installed voice for a language, or null. Bangla never falls back to a non-Bangla voice:
 * an English voice reading Bangla script is unintelligible, which is worse than no audio.
 */
export function pickVoice(voices: readonly VoiceLike[], lang: Lang): VoiceLike | null {
  const preferred = lang === "bn" ? ["bn-bd", "bn-in"] : ["en-gb", "en-in", "en-us"];
  let best: { voice: VoiceLike; score: number } | null = null;
  for (const voice of voices) {
    const l = norm(voice.lang);
    if (!l.startsWith(lang)) continue;
    const rank = preferred.indexOf(l);
    let score = rank >= 0 ? rank : preferred.length;
    if (/natural|neural|online/i.test(voice.name)) score -= 0.5; // usually the clearer voices
    if (voice.default) score -= 0.1;
    if (!best || score < best.score) best = { voice, score };
  }
  return best?.voice ?? null;
}

export type OutputStatus = "ready" | "no-voice" | "unsupported";
export function outputStatus(env: SpeechEnv, lang: Lang): OutputStatus {
  if (!env.speechSynthesis || !env.makeUtterance) return "unsupported";
  return pickVoice(env.speechSynthesis.getVoices(), lang) ? "ready" : "no-voice";
}

/** What to tell someone when an answer cannot be read aloud. */
export function describeOutputProblem(
  problem: "no-voice" | "unsupported" | "failed",
  lang: Lang,
): LocalizedText {
  if (problem === "unsupported")
    return {
      en: "This browser can't read text aloud. Try Chrome, Edge or Safari.",
      bn: "এই ব্রাউজার লেখা পড়ে শোনাতে পারে না। Chrome, Edge বা Safari ব্যবহার করুন।",
    };
  if (problem === "failed")
    return {
      en: "The answer could not be read aloud. You can still read it on screen.",
      bn: "উত্তরটি পড়ে শোনানো যায়নি। পর্দায় পড়ে নিতে পারেন।",
    };
  return lang === "bn"
    ? {
        en: "This device has no Bangla voice, so it can't read answers aloud. Add a Bangla text-to-speech voice in your device's language settings.",
        bn: "এই ডিভাইসে বাংলা কণ্ঠ নেই, তাই উত্তর পড়ে শোনানো যাচ্ছে না। ডিভাইসের ভাষা সেটিংসে বাংলা টেক্সট-টু-স্পিচ কণ্ঠ যোগ করুন।",
      }
    : {
        en: "This device has no English voice, so it can't read answers aloud.",
        bn: "এই ডিভাইসে ইংরেজি কণ্ঠ নেই, তাই উত্তর পড়ে শোনানো যাচ্ছে না।",
      };
}

const SENTENCE = /[^.!?।॥]+[.!?।॥]*/g;

/**
 * Split text into pieces short enough for speech engines (long utterances get cut off or stall in
 * some browsers), breaking at sentence ends and only then at commas or spaces. No lookbehind regex:
 * older Safari versions fail to parse it.
 */
export function splitForSpeech(text: string, max = 170): string[] {
  const clean = tidy(text);
  if (!clean) return [];
  const sentences = (clean.match(SENTENCE) ?? [clean]).map(tidy).filter(Boolean);
  const chunks: string[] = [];
  let current = "";
  const flush = () => {
    if (current) chunks.push(current);
    current = "";
  };
  for (const sentence of sentences) {
    if (sentence.length > max) {
      flush();
      let rest = sentence;
      while (rest.length > max) {
        const window = rest.slice(0, max);
        const cut = Math.max(window.lastIndexOf(","), window.lastIndexOf("،"), window.lastIndexOf(" "));
        const at = cut > max / 3 ? cut + 1 : max;
        chunks.push(tidy(rest.slice(0, at)));
        rest = tidy(rest.slice(at));
      }
      if (rest) chunks.push(rest);
    } else if (tidy(`${current} ${sentence}`).length <= max) {
      current = tidy(`${current} ${sentence}`);
    } else {
      flush();
      current = sentence;
    }
  }
  flush();
  return chunks;
}

const SENTENCE_END = /[.!?।॥]$/;

/** The text read aloud for an advisor answer: title, body, bullets, caution. Never the sources. */
export function buildSpokenText(reply: AdvisorReply, lang: Lang): string {
  const stop = lang === "bn" ? "।" : ".";
  const sentence = (s: string) => {
    const t = tidy(s.replace(/[•·▪●]/g, " "));
    return !t ? "" : SENTENCE_END.test(t) ? t : t + stop;
  };
  // For a declined question the "bullets" are suggested questions, which read poorly aloud.
  const bullets = reply.matched === false ? [] : reply.bullets;
  return [reply.title, reply.body, ...bullets, reply.caution].map(sentence).filter(Boolean).join(" ");
}

export interface SpeakHandlers {
  onEnd(): void;
  onError?(code: string): void;
}

/** Reads text aloud, one short piece at a time. Speaking again or calling stop() cancels what is playing. */
export class Speaker {
  private token = 0;
  private active: SpeakHandlers | null = null;
  private readonly getEnv: () => SpeechEnv;

  /** Pass a function to look the browser's speech objects up each time (voices can appear later). */
  constructor(env: SpeechEnv | (() => SpeechEnv)) {
    this.getEnv = typeof env === "function" ? env : () => env;
  }

  speak(text: string, lang: Lang, handlers: SpeakHandlers): "started" | OutputStatus | "empty" {
    const env = this.getEnv();
    const status = outputStatus(env, lang);
    if (status !== "ready") return status;
    const synth = env.speechSynthesis!;
    const voice = pickVoice(synth.getVoices(), lang)!;
    const chunks = splitForSpeech(text);
    if (!chunks.length) return "empty";

    this.stop();
    const mine = ++this.token;
    this.active = handlers;
    const finish = () => {
      if (mine !== this.token) return;
      this.active = null;
      handlers.onEnd();
    };
    const next = (i: number) => {
      if (mine !== this.token) return;
      if (i >= chunks.length) return finish();
      const u = env.makeUtterance!(chunks[i]!);
      u.voice = voice;
      u.lang = voice.lang;
      u.rate = lang === "bn" ? 0.9 : 1;
      u.onend = () => next(i + 1);
      u.onerror = (e) => {
        if (mine !== this.token) return;
        // "interrupted"/"canceled" is just us stopping; anything else is a real failure.
        if (e.error && e.error !== "interrupted" && e.error !== "canceled") handlers.onError?.(e.error);
        finish();
      };
      synth.speak(u);
    };
    next(0);
    return "started";
  }

  /** Stop speaking now. The handler of whatever was playing gets onEnd. */
  stop(): void {
    const playing = this.active;
    this.token++;
    this.active = null;
    this.getEnv().speechSynthesis?.cancel();
    playing?.onEnd();
  }
}

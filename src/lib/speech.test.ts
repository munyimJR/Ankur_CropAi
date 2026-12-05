import { describe, it, expect, beforeEach } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import {
  Recognizer,
  Speaker,
  browserSpeechEnv,
  buildSpokenText,
  describeOutputProblem,
  describeSpeechError,
  inputStatus,
  outputStatus,
  pickVoice,
  speechLanguages,
  splitForSpeech,
  type RecognitionCtor,
  type RecognitionLike,
  type SpeechEnv,
  type SynthLike,
  type UtteranceLike,
  type VoiceLike,
} from "./speech";
import type { AdvisorReply } from "@/services/types";

// ------------------------------------------------------------------------------------ fakes
class FakeRecognition implements RecognitionLike {
  static instances: FakeRecognition[] = [];
  static failStart = false;
  lang = "";
  continuous = true;
  interimResults = false;
  maxAlternatives = 0;
  onresult: RecognitionLike["onresult"] = null;
  onerror: RecognitionLike["onerror"] = null;
  onend: RecognitionLike["onend"] = null;
  started = false;
  stopped = false;
  aborted = false;
  constructor() {
    FakeRecognition.instances.push(this);
  }
  start() {
    if (FakeRecognition.failStart) throw new Error("InvalidStateError");
    this.started = true;
  }
  stop() {
    this.stopped = true;
  }
  abort() {
    this.aborted = true;
  }
  // helpers the tests use to play the browser's part
  say(parts: { t: string; final?: boolean }[]) {
    const results = parts.map((p) => Object.assign([{ transcript: p.t }], { isFinal: !!p.final }));
    this.onresult?.({ resultIndex: 0, results: results as never });
  }
  fail(code: string) {
    this.onerror?.({ error: code });
  }
  end() {
    this.onend?.();
  }
}

class FakeSynth implements SynthLike {
  spoken: UtteranceLike[] = [];
  cancelled = 0;
  constructor(public voices: VoiceLike[]) {}
  getVoices() {
    return this.voices;
  }
  speak(u: UtteranceLike) {
    this.spoken.push(u);
  }
  cancel() {
    this.cancelled++;
  }
}

const makeUtterance = (text: string): UtteranceLike => ({
  text, lang: "", voice: null, rate: 1, onend: null, onerror: null,
});

function env(over: Partial<SpeechEnv> = {}): SpeechEnv {
  return {
    SpeechRecognition: FakeRecognition as unknown as RecognitionCtor,
    speechSynthesis: new FakeSynth([]),
    makeUtterance,
    secure: true,
    ...over,
  };
}

const BN = { lang: "bn-BD", name: "Bangla (Bangladesh)" };
const EN = { lang: "en-US", name: "English (US)" };

function recorder() {
  const log: string[] = [];
  return {
    log,
    handlers: {
      onInterim: (t: string) => log.push(`interim:${t}`),
      onFinal: (t: string) => log.push(`final:${t}`),
      onError: (c: string) => log.push(`error:${c}`),
      onEnd: () => log.push("end"),
    },
  };
}

beforeEach(() => {
  FakeRecognition.instances = [];
  FakeRecognition.failStart = false;
});

const last = () => FakeRecognition.instances[FakeRecognition.instances.length - 1]!;

// -------------------------------------------------------------------------------- recognizer
describe("Recognizer", () => {
  it("listens in the right language with interim results and a single utterance", () => {
    const r = recorder();
    const rec = new Recognizer(env(), "bn", r.handlers);
    expect(rec.start()).toBe(true);
    expect(rec.listening).toBe(true);
    expect(last().lang).toBe("bn-BD");
    expect(last().interimResults).toBe(true);
    expect(last().continuous).toBe(false);
    expect(last().started).toBe(true);

    new Recognizer(env(), "en", recorder().handlers).start();
    expect(last().lang).toBe("en-US");
  });

  it("ignores a second start while already listening", () => {
    const rec = new Recognizer(env(), "bn", recorder().handlers);
    expect(rec.start()).toBe(true);
    expect(rec.start()).toBe(false);
    expect(FakeRecognition.instances).toHaveLength(1);
  });

  it("reports unsupported and insecure environments instead of starting", () => {
    const a = recorder();
    expect(new Recognizer(env({ SpeechRecognition: undefined }), "bn", a.handlers).start()).toBe(false);
    expect(a.log).toEqual(["error:unsupported", "end"]);
    const b = recorder();
    expect(new Recognizer(env({ secure: false }), "bn", b.handlers).start()).toBe(false);
    expect(b.log).toEqual(["error:insecure", "end"]);
    expect(FakeRecognition.instances).toHaveLength(0);
    expect(inputStatus(env())).toBe("ready");
    expect(inputStatus(env({ SpeechRecognition: undefined }))).toBe("unsupported");
    expect(inputStatus(env({ secure: false }))).toBe("insecure");
  });

  it("streams interim text and delivers one final result before the end", () => {
    const r = recorder();
    new Recognizer(env(), "bn", r.handlers).start();
    last().say([{ t: "ধান" }]);
    last().say([{ t: "ধান কখন" }]);
    last().say([{ t: "ধান কখন কাটব", final: true }]);
    last().end();
    expect(r.log).toEqual(["interim:ধান", "interim:ধান কখন", "interim:ধান কখন কাটব", "final:ধান কখন কাটব", "end"]);
  });

  it("joins several results into one tidy sentence", () => {
    const r = recorder();
    new Recognizer(env(), "bn", r.handlers).start();
    last().say([{ t: " ইউরিয়া সার", final: true }, { t: "  কখন দিব ", final: true }]);
    last().end();
    expect(r.log).toContain("final:ইউরিয়া সার কখন দিব");
  });

  it("stop() asks the engine to finish, and keeps an interim result the engine never finalised", () => {
    const r = recorder();
    const rec = new Recognizer(env(), "bn", r.handlers);
    rec.start();
    last().say([{ t: "বৃষ্টি হবে কি" }]); // still interim
    rec.stop();
    expect(last().stopped).toBe(true);
    last().end();
    expect(r.log.slice(-2)).toEqual(["final:বৃষ্টি হবে কি", "end"]);
    expect(rec.listening).toBe(false);
  });

  it("says no-speech when the session ends without any words", () => {
    const r = recorder();
    new Recognizer(env(), "bn", r.handlers).start();
    last().end();
    expect(r.log).toEqual(["error:no-speech", "end"]);
  });

  it.each(["not-allowed", "audio-capture", "network", "service-not-allowed"])(
    "reports %s once and does not deliver text or a bogus no-speech",
    (code) => {
      const r = recorder();
      new Recognizer(env(), "bn", r.handlers).start();
      last().fail(code);
      last().end();
      expect(r.log).toEqual([`error:${code}`, "end"]);
    },
  );

  it("quietly retries Bangla in the other dialect when bn-BD is not supported", () => {
    const r = recorder();
    const rec = new Recognizer(env(), "bn", r.handlers);
    rec.start();
    last().fail("language-not-supported");
    expect(r.log).toEqual([]); // nothing shown to the user yet
    last().end();
    expect(FakeRecognition.instances).toHaveLength(2);
    expect(last().lang).toBe("bn-IN");
    last().say([{ t: "মাটি পরীক্ষা", final: true }]);
    last().end();
    expect(r.log).toEqual(["interim:মাটি পরীক্ষা", "final:মাটি পরীক্ষা", "end"]);
  });

  it("gives up with language-not-supported when no dialect works", () => {
    const r = recorder();
    new Recognizer(env(), "bn", r.handlers).start();
    last().fail("language-not-supported");
    last().end();
    last().fail("language-not-supported");
    last().end();
    expect(r.log).toEqual(["error:language-not-supported", "end"]);
    expect(speechLanguages("bn")).toEqual(["bn-BD", "bn-IN"]);
  });

  it("does not retry English (there is only one language to try)", () => {
    const r = recorder();
    new Recognizer(env(), "en", r.handlers).start();
    last().fail("language-not-supported");
    last().end();
    expect(r.log).toEqual(["error:language-not-supported", "end"]);
    expect(FakeRecognition.instances).toHaveLength(1);
  });

  it("abort() discards everything, ends once, and ignores late events from the old session", () => {
    const r = recorder();
    const rec = new Recognizer(env(), "bn", r.handlers);
    rec.start();
    const old = last();
    old.say([{ t: "কিছু", final: true }]);
    rec.abort();
    expect(old.aborted).toBe(true);
    expect(rec.listening).toBe(false);
    old.say([{ t: "দেরিতে আসা", final: true }]);
    old.fail("aborted");
    old.end();
    expect(r.log).toEqual(["interim:কিছু", "end"]); // no final, no error, a single end
  });

  it("can start a fresh session after an abort, unaffected by the old one", () => {
    const r = recorder();
    const rec = new Recognizer(env(), "bn", r.handlers);
    rec.start();
    const old = last();
    rec.abort();
    expect(rec.start()).toBe(true);
    expect(last()).not.toBe(old);
    last().say([{ t: "ধান", final: true }]);
    old.end(); // a late end from the aborted session must not close the new one
    expect(rec.listening).toBe(true);
    last().end();
    expect(r.log.filter((l) => l.startsWith("final:"))).toEqual(["final:ধান"]);
  });

  it("recovers when the engine refuses to start", () => {
    FakeRecognition.failStart = true;
    const r = recorder();
    const rec = new Recognizer(env(), "bn", r.handlers);
    rec.start();
    expect(r.log).toEqual(["error:start-failed", "end"]);
    expect(rec.listening).toBe(false);
  });

  it("treats an engine-initiated abort as a quiet end, not a failure to report as no-speech", () => {
    const r = recorder();
    new Recognizer(env(), "bn", r.handlers).start();
    last().fail("aborted");
    last().end();
    expect(r.log).toEqual(["error:aborted", "end"]);
    expect(describeSpeechError("aborted")).toBeNull();
  });
});

describe("describeSpeechError", () => {
  it("has a bilingual message for every common failure", () => {
    for (const code of ["unsupported", "insecure", "not-allowed", "no-speech", "audio-capture", "network", "language-not-supported"]) {
      const m = describeSpeechError(code);
      expect(m?.en.length, code).toBeGreaterThan(10);
      expect(m?.bn.length, code).toBeGreaterThan(10);
      expect(m?.bn, code).toMatch(/[ঀ-৿]/); // really Bangla script
    }
  });
  it("falls back to a generic message for unknown codes", () => {
    expect(describeSpeechError("something-new")?.en).toMatch(/stopped unexpectedly/);
  });
});

// ----------------------------------------------------------------------------------- voices
describe("pickVoice", () => {
  it("prefers Bangladesh Bangla, then India Bangla", () => {
    expect(pickVoice([{ lang: "bn-IN", name: "India" }, BN], "bn")).toBe(BN);
    const india = { lang: "bn-IN", name: "India" };
    expect(pickVoice([EN, india], "bn")).toBe(india);
  });
  it("understands the underscore form some platforms report", () => {
    const v = { lang: "bn_BD", name: "Android Bangla" };
    expect(pickVoice([EN, v], "bn")).toBe(v);
  });
  it("prefers a natural/neural voice within the same language", () => {
    const plain = { lang: "bn-BD", name: "Bangla" };
    const natural = { lang: "bn-BD", name: "Microsoft Nabanita Online (Natural) - Bangla (Bangladesh)" };
    expect(pickVoice([plain, natural], "bn")).toBe(natural);
  });
  it("NEVER reads Bangla with a non-Bangla voice", () => {
    expect(pickVoice([EN, { lang: "hi-IN", name: "Hindi" }], "bn")).toBeNull();
    expect(pickVoice([], "bn")).toBeNull();
  });
  it("picks an English voice for English, and none for a Bangla-only device", () => {
    expect(pickVoice([BN, EN], "en")).toBe(EN);
    expect(pickVoice([BN], "en")).toBeNull();
  });
  it("reports whether output is possible", () => {
    expect(outputStatus(env({ speechSynthesis: undefined }), "bn")).toBe("unsupported");
    expect(outputStatus(env({ speechSynthesis: new FakeSynth([EN]) }), "bn")).toBe("no-voice");
    expect(outputStatus(env({ speechSynthesis: new FakeSynth([BN]) }), "bn")).toBe("ready");
  });
});

// ---------------------------------------------------------------------------------- chunking
describe("splitForSpeech", () => {
  it("returns nothing for empty text and one piece for short text", () => {
    expect(splitForSpeech("")).toEqual([]);
    expect(splitForSpeech("   \n ")).toEqual([]);
    expect(splitForSpeech("Water the field.")).toEqual(["Water the field."]);
  });

  it("splits Bangla on the danda and merges short sentences up to the limit", () => {
    const text = "ধানে পানি দিন। সার দেবেন না। রোগ দেখলে অফিসারকে জানান।";
    // 26 is just above the longest sentence (25) and below any two merged, so each stays on its own
    expect(splitForSpeech(text, 26)).toEqual(["ধানে পানি দিন।", "সার দেবেন না।", "রোগ দেখলে অফিসারকে জানান।"]);
    expect(splitForSpeech(text, 400)).toEqual([text]);
  });

  it("breaks an over-long sentence at commas or spaces, never mid-word when it can help it", () => {
    const long = "Check the plants every morning, look under the leaves, note how many are affected and write it down in your notebook before deciding anything at all";
    const chunks = splitForSpeech(long, 60);
    expect(chunks.length).toBeGreaterThan(2);
    for (const c of chunks) expect(c.length).toBeLessThanOrEqual(60);
    expect(chunks.join(" ").replace(/\s+/g, " ")).toBe(long); // nothing lost, nothing duplicated
  });

  it("never loses or reorders words, whatever the limit", () => {
    const text = "Alternate wetting and drying saves water. Keep 2–3 cm of water during flowering! Drain 10–12 days before harvest? Yes. ধান কাটার আগে পানি সরিয়ে দিন। শেষ।";
    for (const max of [15, 30, 50, 100, 170]) {
      const chunks = splitForSpeech(text, max);
      expect(chunks.every(Boolean)).toBe(true);
      expect(chunks.join(" ").replace(/\s+/g, " ")).toBe(text.replace(/\s+/g, " "));
    }
  });

  it("does not use regex lookbehind, which older Safari cannot even parse", () => {
    const source = readFileSync(join(__dirname, "speech.ts"), "utf8");
    expect(source).not.toMatch(/\(\?<[=!]/);
  });
});

// -------------------------------------------------------------------------------- spoken text
describe("buildSpokenText", () => {
  const reply = (over: Partial<AdvisorReply> = {}): AdvisorReply => ({
    id: "a", topic: "water_awd", title: "Save water with AWD", body: "Let the field dry a little between waterings",
    bullets: ["Use a perforated pipe", "Keep 2–3 cm of water at flowering."], caution: "Check with your officer",
    followUps: ["Another question?"], kind: "general", matched: true,
    sourceCitations: ["Ankur knowledge base: Water management", "Referenced by the knowledge base, not independently verified: BRRI"],
    ...over,
  });

  it("reads title, body, bullets and caution in order, ending each with a full stop", () => {
    expect(buildSpokenText(reply(), "en")).toBe(
      "Save water with AWD. Let the field dry a little between waterings. Use a perforated pipe. Keep 2–3 cm of water at flowering. Check with your officer.",
    );
  });

  it("uses the Bangla danda for Bangla and never doubles punctuation", () => {
    const text = buildSpokenText(reply({ title: "পানি বাঁচান", body: "জমি একটু শুকাতে দিন।", bullets: ["পাইপ ব্যবহার করুন"], caution: "অফিসারকে জিজ্ঞাসা করুন" }), "bn");
    expect(text).toBe("পানি বাঁচান। জমি একটু শুকাতে দিন। পাইপ ব্যবহার করুন। অফিসারকে জিজ্ঞাসা করুন।");
    expect(text).not.toMatch(/।।|\.\./);
  });

  it("never reads the sources or follow-up questions aloud", () => {
    const text = buildSpokenText(reply(), "en");
    expect(text).not.toMatch(/knowledge base|BRRI|Another question/i);
  });

  it("skips suggested questions when the advisor declined, and drops bullet glyphs", () => {
    const declined = reply({ matched: false, bullets: ["How do I save water?", "When to apply urea?"] });
    expect(buildSpokenText(declined, "en")).not.toMatch(/How do I save water/);
    expect(buildSpokenText(reply({ bullets: ["• one", "▪ two"] }), "en")).toContain("one. two.");
  });
});

// ---------------------------------------------------------------------------------- speaker
describe("Speaker", () => {
  const setup = (voices: VoiceLike[] = [BN, EN]) => {
    const synth = new FakeSynth(voices);
    return { synth, speaker: new Speaker(env({ speechSynthesis: synth })) };
  };
  const events = () => {
    const log: string[] = [];
    return { log, h: { onEnd: () => log.push("end"), onError: (c: string) => log.push(`error:${c}`) } };
  };

  it("speaks one piece at a time with the chosen voice, language and a gentler Bangla rate", () => {
    const { synth, speaker } = setup();
    const e = events();
    const text = "প্রথম বাক্য। দ্বিতীয় বাক্য। তৃতীয় বাক্য।";
    // force several pieces by speaking a long text
    const long = Array(12).fill("এটি একটি দীর্ঘ বাক্য যা ভেঙে পড়া উচিত।").join(" ");
    expect(speaker.speak(long, "bn", e.h)).toBe("started");
    expect(synth.spoken).toHaveLength(1); // only the first piece is queued
    const first = synth.spoken[0]!;
    expect(first.voice).toBe(BN);
    expect(first.lang).toBe("bn-BD");
    expect(first.rate).toBeCloseTo(0.9);
    first.onend?.();
    expect(synth.spoken).toHaveLength(2); // the next piece starts when the previous one ends
    expect(text.length).toBeGreaterThan(0);
  });

  it("calls onEnd exactly once, after the last piece", () => {
    const { synth, speaker } = setup();
    const e = events();
    speaker.speak("One short sentence.", "en", e.h);
    expect(e.log).toEqual([]);
    synth.spoken[0]!.onend?.();
    expect(e.log).toEqual(["end"]);
    expect(synth.spoken[0]!.rate).toBe(1);
    expect(synth.spoken[0]!.voice).toBe(EN);
  });

  it("refuses to read Bangla with no Bangla voice, and says why", () => {
    const { synth, speaker } = setup([EN]);
    expect(speaker.speak("ধান", "bn", events().h)).toBe("no-voice");
    expect(synth.spoken).toHaveLength(0);
  });

  it("reports unsupported browsers and empty text", () => {
    expect(new Speaker(env({ speechSynthesis: undefined })).speak("x", "en", events().h)).toBe("unsupported");
    expect(setup().speaker.speak("   ", "en", events().h)).toBe("empty");
  });

  it("speaking again cancels the earlier speech and ignores its stale callbacks", () => {
    const { synth, speaker } = setup();
    const a = events();
    const b = events();
    speaker.speak("First answer.", "en", a.h);
    const stale = synth.spoken[0]!;
    speaker.speak("Second answer.", "en", b.h);
    expect(a.log).toEqual(["end"]); // the first one was told it is over
    stale.onend?.(); // a late callback from the cancelled utterance
    expect(b.log).toEqual([]);
    expect(synth.spoken).toHaveLength(2);
    synth.spoken[1]!.onend?.();
    expect(b.log).toEqual(["end"]);
  });

  it("stop() cancels playback, notifies once, and stops queued pieces", () => {
    const { synth, speaker } = setup();
    const e = events();
    speaker.speak(Array(12).fill("This is a fairly long sentence for splitting.").join(" "), "en", e.h);
    const cancelsBefore = synth.cancelled;
    speaker.stop();
    expect(synth.cancelled).toBeGreaterThan(cancelsBefore);
    expect(e.log).toEqual(["end"]);
    synth.spoken[0]!.onend?.(); // would have started piece two
    expect(synth.spoken).toHaveLength(1);
    speaker.stop(); // idempotent
    expect(e.log).toEqual(["end"]);
  });

  it("notices a voice that is installed after the speaker was created", () => {
    const synth = new FakeSynth([EN]);
    const speaker = new Speaker(() => env({ speechSynthesis: synth }));
    expect(speaker.speak("ধান", "bn", events().h)).toBe("no-voice");
    synth.voices = [EN, BN]; // the user installs a Bangla voice
    expect(speaker.speak("ধান", "bn", events().h)).toBe("started");
    expect(synth.spoken[0]!.voice).toBe(BN);
  });

  it("reports real synthesis failures but not our own cancellations", () => {
    const { synth, speaker } = setup();
    const e = events();
    speaker.speak("Hello there.", "en", e.h);
    synth.spoken[0]!.onerror?.({ error: "synthesis-failed" });
    expect(e.log).toEqual(["error:synthesis-failed", "end"]);

    const f = events();
    speaker.speak("Hello again.", "en", f.h);
    synth.spoken[1]!.onerror?.({ error: "interrupted" });
    expect(f.log).toEqual(["end"]);
  });
});

// ------------------------------------------------------------------------------ environment
describe("browserSpeechEnv", () => {
  const fakeWindow = (extra: Record<string, unknown>) => extra as never;

  it("prefers the standard recognition constructor and falls back to webkit", () => {
    class Std {}
    class Webkit {}
    expect(browserSpeechEnv(fakeWindow({ SpeechRecognition: Std, webkitSpeechRecognition: Webkit })).SpeechRecognition).toBe(Std);
    expect(browserSpeechEnv(fakeWindow({ webkitSpeechRecognition: Webkit })).SpeechRecognition).toBe(Webkit);
    expect(browserSpeechEnv(fakeWindow({})).SpeechRecognition).toBeUndefined();
  });

  it("is secure unless the browser says otherwise", () => {
    expect(browserSpeechEnv(fakeWindow({ isSecureContext: true })).secure).toBe(true);
    expect(browserSpeechEnv(fakeWindow({ isSecureContext: false })).secure).toBe(false);
    expect(browserSpeechEnv(fakeWindow({})).secure).toBe(true);
  });

  it("can build utterances only when the browser has them", () => {
    class Utt { constructor(public text: string) {} }
    const withUtt = browserSpeechEnv(fakeWindow({ SpeechSynthesisUtterance: Utt }));
    expect((withUtt.makeUtterance?.("hi") as unknown as Utt).text).toBe("hi");
    expect(browserSpeechEnv(fakeWindow({})).makeUtterance).toBeUndefined();
  });
});


describe("describeOutputProblem", () => {
  it("explains a missing Bangla voice in both languages and says how to fix it", () => {
    const m = describeOutputProblem("no-voice", "bn");
    expect(m.en).toMatch(/no Bangla voice/);
    expect(m.en).toMatch(/language settings/);
    expect(m.bn).toMatch(/[ঀ-৿]/);
  });
  it("has distinct, bilingual messages for the other problems", () => {
    const all = [describeOutputProblem("unsupported", "en"), describeOutputProblem("failed", "en"), describeOutputProblem("no-voice", "en")];
    expect(new Set(all.map((m) => m.en)).size).toBe(3);
    for (const m of all) expect(m.bn).toMatch(/[ঀ-৿]/);
  });
});

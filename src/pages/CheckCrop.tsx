import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  UploadCloud,
  ImagePlus,
  ScanLine,
  Check,
  ArrowUpRight,
  ShieldCheck,
  Leaf,
  RotateCcw,
  AlertTriangle,
} from "lucide-react";
import { motion } from "motion/react";
import { useApp, useResource } from "../state";
import { PageHead, Demo, LiveBadge } from "../components/common";
import { EvidenceMap } from "../components/EvidenceMap";
import { RecentChecks } from "../components/RecentChecks";
import { CROPS } from "../lib/crops";
import { describeError } from "../lib/errors";
import { SAMPLE_LEAVES, type SampleLeaf } from "../lib/sampleLeaves";
import {
  analyzeCropImage,
  explainCropImage,
  fetchCropCoverage,
  validateImage,
  supportedClasses,
  submitScanFeedback,
  ANALYSIS_STAGES,
  type AnalysisStage,
} from "../services/analysis.service";
import { getServiceMode } from "../services/config";
import { ServiceError } from "../services/http";
import { useConnection } from "../services/status";
import {
  ABSTAIN_REASONS,
  type CropId,
  type CropAnalysisResult,
  type CropCoverage,
  type CropExplanation,
} from "../services/types";

/** True when the server deliberately withheld a diagnosis (no confident match or no model). */
function isWithheld(r: CropAnalysisResult): boolean {
  const reason = r.lowConfidenceReason;
  return (
    !!reason &&
    (reason === "unsupported_crop" ||
      (ABSTAIN_REASONS as readonly string[]).includes(reason))
  );
}

/** Short, farmer-readable explanation of why a result carries no confident diagnosis. */
function lowConfidenceCopy(
  r: CropAnalysisResult,
  t: (en: string, bn: string) => string,
): string | null {
  const reason = r.lowConfidenceReason;
  if (reason === "unsupported_crop")
    return t(
      "Ankur has no AI model for this crop yet, so nothing was inferred from your photo.",
      "এই ফসলের জন্য অঙ্কুরের এখনো AI মডেল নেই, তাই আপনার ছবি থেকে কিছু অনুমান করা হয়নি।",
    );
  if (reason === "crop_mismatch")
    return t(
      "This photo looks more like a different crop than the one you selected. Check that you chose the right crop.",
      "ছবিটি আপনার বেছে নেওয়া ফসলের চেয়ে অন্য ফসলের মতো দেখাচ্ছে। সঠিক ফসল বেছেছেন কিনা দেখুন।",
    );
  if (reason && (ABSTAIN_REASONS as readonly string[]).includes(reason))
    return t(
      "The model isn't sure enough to name a condition for this photo, so none is shown. Try a closer, sharper photo of a single leaf in daylight.",
      "এই ছবির জন্য মডেল যথেষ্ট নিশ্চিত নয়, তাই কোনো রোগের নাম দেখানো হয়নি। দিনের আলোতে একটি পাতার কাছ থেকে স্পষ্ট ছবি তুলে আবার চেষ্টা করুন।",
    );
  if (r.lowConfidence)
    return t(
      "Low confidence. Symptoms may be unclear, mixed, or affected by lighting. Inspect the leaf in daylight.",
      "কনফিডেন্স কম। লক্ষণ স্পষ্ট নয় বা আলোর প্রভাব থাকতে পারে। দিনের আলোতে পাতা আবার দেখুন।",
    );
  return null;
}
export function CheckCrop() {
  const { t, lang, farm, notify, isAuthenticated, profile } = useApp();
  const live = getServiceMode() === "api";
  const connection = useConnection(); // hooks must run unconditionally
  const offline = live && connection === "offline";
  const [file, setFile] = useState<File>(),
    [preview, setPreview] = useState(""),
    [crop, setCrop] = useState<CropId>("rice"),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [stage, setStage] = useState<AnalysisStage>("upload"),
    [result, setResult] = useState<CropAnalysisResult>(),
    [dragging, setDragging] = useState(false),
    [feedbackGiven, setFeedbackGiven] = useState<boolean | null>(null),
    [explanation, setExplanation] = useState<CropExplanation>(),
    [explainBusy, setExplainBusy] = useState(false),
    [explainError, setExplainError] = useState("");
  const input = useRef<HTMLInputElement>(null),
    token = useRef(0);
  // What the server's models can really do, per crop (API mode only).
  const coverage = useResource<CropCoverage[]>(
    () => (live ? fetchCropCoverage() : Promise.resolve([])),
    [live],
  );
  const coverageKnown = live && !coverage.error && !!coverage.data?.length;
  const cov = coverage.data?.find((c) => c.crop === crop);
  const unsupportedCrop = coverageKnown && !!cov && !cov.supported;
  useEffect(
    () => () => {
      token.current++;
    },
    [],
  );
  useEffect(() => {
    // A new result or photo invalidates any explanation drawn for the previous one.
    setExplanation(undefined);
    setExplainError("");
  }, [result, file]);
  useEffect(() => {
    if (!file) {
      setPreview("");
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  async function accept(f?: File) {
    setError("");
    setResult(undefined);
    const v = validateImage(f);
    if (!v.ok) {
      setError(
        t(
          "Choose a JPG, PNG or WebP image under 8 MB.",
          "৮ মেগাবাইটের কম JPG, PNG বা WebP ছবি দিন।",
        ),
      );
      return;
    }
    try {
      const image = await createImageBitmap(f!);
      image.close();
      setFile(f);
    } catch {
      setError(
        t(
          "This image cannot be opened. Please choose another file.",
          "এই ছবি খোলা যাচ্ছে না। অন্য একটি ছবি দিন।",
        ),
      );
    }
  }
  const stageLabels = live
    ? {
        upload: t("Uploading your photo", "ছবি আপলোড হচ্ছে"),
        prepare: t("Preparing the image", "ছবি প্রস্তুত করা হচ্ছে"),
        inspect: t("Running the disease model", "রোগ শনাক্তকরণ মডেল চলছে"),
        compare: t("Comparing with known conditions", "পরিচিত অবস্থার সাথে মেলানো হচ্ছে"),
        guidance: t("Preparing guidance", "নির্দেশনা তৈরি হচ্ছে"),
      }
    : {
        upload: t("Preparing your image", "ছবি প্রস্তুত হচ্ছে"),
        prepare: t("Checking the file", "ফাইল পরীক্ষা হচ্ছে"),
        inspect: t("Loading demo classes", "ডেমো শ্রেণি লোড হচ্ছে"),
        compare: t("Preparing a sample result", "নমুনা ফলাফল তৈরি হচ্ছে"),
        guidance: t("Gathering general guidance", "সাধারণ নির্দেশনা সংগ্রহ হচ্ছে"),
      };
  async function sample(leaf: SampleLeaf) {
    try {
      const r = await fetch(leaf.file);
      if (!r.ok) throw Error();
      // The server's model for this crop must be the one that looks at it.
      setCrop(leaf.crop);
      await accept(
        new File([await r.blob()], `sample-${leaf.id}.webp`, {
          type: "image/webp",
        }),
      );
    } catch {
      setError(
        t(
          "Sample image unavailable. Upload your own image to continue.",
          "নমুনা ছবি পাওয়া যায়নি। নিজের ছবি দিন।",
        ),
      );
    }
  }
  async function showEvidence(forCrop: CropId) {
    if (!file) return;
    setExplainBusy(true);
    setExplainError("");
    try {
      setExplanation(await explainCropImage({ image: file, crop: forCrop }));
    } catch (err) {
      const m = describeError(err);
      setExplainError(t(m.en, m.bn));
    } finally {
      setExplainBusy(false);
    }
  }
  async function analyze() {
    if (!file) return;
    setBusy(true);
    setError("");
    setResult(undefined);
    const id = ++token.current;
    try {
      const data = await analyzeCropImage(
        { image: file, crop, farmId: farm?.id },
        (s) => {
          if (id === token.current) setStage(s);
        },
      );
      if (id === token.current) setResult(data);
    } catch (err) {
      if (id === token.current) {
        const known = err instanceof ServiceError && err.code === "invalid_input";
        const msg = describeError(err);
        const base =
          known && ["type", "size", "empty"].includes(err.message)
            ? t(
                "Choose a JPG, PNG or WebP image under 8 MB.",
                "৮ মেগাবাইটের কম JPG, PNG বা WebP ছবি দিন।",
              )
            : t(msg.en, msg.bn);
        setError(
          profile.simulateErrors
            ? `${base} ${t("(Simulated connection problems are on in Settings.)", "(সেটিংসে সংযোগ সমস্যা দেখানো চালু আছে।)")}`
            : base,
        );
      }
    } finally {
      if (id === token.current) setBusy(false);
    }
  }
  return (
    <>
      <PageHead
        title={t(
          "A closer look. A clearer next step.",
          "কাছে থেকে দেখুন। পরবর্তী পদক্ষেপ জানুন।",
        )}
        description={
          live
            ? t(
                "Upload one leaf and get a model-based check, with guidance on what to do next.",
                "একটি পাতার ছবি দিন। মডেল পরীক্ষা করে পরবর্তী করণীয় জানাবে।",
              )
            : t(
                "Start with a leaf. Explore what a crop check could tell you.",
                "একটি পাতার ছবি দিয়ে ফসল যাচাইয়ের নমুনা দেখুন।",
              )
        }
      >
        <div className="flex items-center gap-2">
          {live && !offline ? (
            <LiveBadge>{t("SELF-HOSTED AI MODEL", "নিজস্ব AI মডেল")}</LiveBadge>
          ) : (
            <Demo>
              {offline
                ? t("SERVER OFFLINE · SAMPLES", "সার্ভার অফলাইন · নমুনা")
                : t("DEMO MODE", "ডেমো মোড")}
            </Demo>
          )}
          <Link
            to="/app/models"
            className="btn outline"
            style={{ fontSize: "12px", padding: "5px 12px" }}
            title={t("See the models, their data and accuracy", "মডেল, তার ডেটা ও নির্ভুলতা দেখুন")}
          >
            {t("About the AI models ↗", "AI মডেল সম্পর্কে ↗")}
          </Link>
        </div>
      </PageHead>
      <div className="scan-layout">
        <section className="panel scan-input">
          <div className="panel-heading">
            <h2>
              <ScanLine size={22} />
              {t("Check your crop", "আপনার ফসল যাচাই")}
            </h2>
            <span className="step-pill">1 / 2</span>
          </div>
          <label>
            {t("Which crop are you checking?", "কোন ফসল যাচাই করবেন?")}
            <select
              value={crop}
              disabled={busy}
              onChange={(e) => {
                setCrop(e.target.value as CropId);
                setResult(undefined);
              }}
            >
              {CROPS.map((c) => {
                const covered = coverage.data?.find((x) => x.crop === c.id);
                const noModel = coverageKnown && covered && !covered.supported;
                return (
                  <option key={c.id} value={c.id}>
                    {c.name[lang]}
                    {noModel ? ` — ${t("no AI model yet", "এখনো AI মডেল নেই")}` : ""}
                  </option>
                );
              })}
            </select>
          </label>
          {unsupportedCrop && (
            <div className="notice-soft" role="note">
              <AlertTriangle size={18} />
              <p>
                {t(
                  "Ankur has no AI disease model for this crop yet. You can still upload a photo, but you will get advice to contact an agriculture officer, not a diagnosis.",
                  "এই ফসলের জন্য অঙ্কুরের এখনো AI রোগ-মডেল নেই। ছবি দিতে পারবেন, কিন্তু রোগনির্ণয়ের বদলে কৃষি কর্মকর্তার সাথে যোগাযোগের পরামর্শ পাবেন।",
                )}
              </p>
            </div>
          )}
          <input
            ref={input}
            type="file"
            className="sr-only"
            tabIndex={-1}
            aria-label={t("Choose crop image", "ফসলের ছবি বেছে নিন")}
            accept="image/jpeg,image/png,image/webp"
            onChange={(e) => {
              void accept(e.target.files?.[0]);
              e.target.value = "";
            }}
            disabled={busy}
          />
          <button
            type="button"
            disabled={busy}
            className={
              "upload-zone " +
              (preview ? "has-image " : "") +
              (dragging ? "dragging" : "")
            }
            onClick={() => input.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              if (!busy) void accept(e.dataTransfer.files[0]);
            }}
          >
            {preview ? (
              <>
                <img
                  src={preview}
                  alt={t("Your uploaded crop image", "আপনার দেওয়া ফসলের ছবি")}
                />
                <span className="image-change">
                  <ImagePlus size={16} />
                  {t("Change photo", "ছবি বদলান")}
                </span>
                {busy && (
                  <motion.span
                    className="scan-line"
                    animate={{ top: ["10%", "90%", "10%"] }}
                    transition={{ duration: 2.5, repeat: Infinity }}
                  />
                )}
              </>
            ) : (
              <>
                <span className="upload-icon">
                  <UploadCloud size={32} />
                </span>
                <h3>
                  {t(
                    "A little leaf. A lot to learn.",
                    "ছোট্ট পাতা, জানার অনেক কিছু।",
                  )}
                </h3>
                <p>
                  {t(
                    "Drop your crop photo here, or click to browse",
                    "ছবি এখানে দিন, বা বেছে নিতে ক্লিক করুন",
                  )}
                </p>
                <span className="small muted">
                  JPG, PNG, WebP · {t("Up to 8 MB", "সর্বোচ্চ ৮ মেগাবাইট")}
                </span>
              </>
            )}
          </button>
          {!preview && (
            <div className="sample-list">
              <p className="sample-intro">
                {t(
                  "Just looking around? Try a sample leaf.",
                  "ঘুরে দেখছেন? নমুনা পাতা দিয়ে দেখুন।",
                )}
              </p>
              {SAMPLE_LEAVES.map((leaf) => (
                <button
                  key={leaf.id}
                  type="button"
                  className="sample-button"
                  onClick={() => void sample(leaf)}
                >
                  <img src={leaf.file} alt="" />
                  <span>
                    <strong>{leaf.name[lang]}</strong>
                    <small>{leaf.expect[lang]}</small>
                  </span>
                  <ArrowUpRight size={17} />
                </button>
              ))}
              <p className="sample-note">
                {t(
                  "These photos were chosen to show how Ankur behaves. They are not a test of how accurate it is.",
                  "এই ছবিগুলো অঙ্কুর কেমন আচরণ করে তা দেখাতে বাছা হয়েছে। এটি নির্ভুলতার পরীক্ষা নয়।",
                )}
              </p>
            </div>
          )}
          {file && (
            <p className="file-caption">
              {file.name} · {(file.size / 1024 / 1024).toFixed(2)} MB
            </p>
          )}
          {error && (
            <div className="error-text" role="alert">
              {error}
            </div>
          )}
          <button
            className="btn primary full"
            onClick={analyze}
            disabled={!file || busy}
          >
            <ScanLine size={19} />
            {busy
              ? live
                ? t("Analyzing…", "বিশ্লেষণ চলছে…")
                : t("Preparing your demo…", "ডেমো প্রস্তুত হচ্ছে…")
              : t("Analyze Crop", "ফসল বিশ্লেষণ করুন")}
            <ArrowUpRight size={19} />
          </button>
          <p className="privacy-note">
            <ShieldCheck size={15} />
            {offline
              ? t(
                  "The AI server can't be reached right now. Results will be browser-made samples, and your photo stays on this device.",
                  "AI সার্ভারে এখন সংযোগ নেই। ফলাফল ব্রাউজারে তৈরি নমুনা হবে এবং আপনার ছবি এই ডিভাইসেই থাকবে।",
                )
              : live
              ? isAuthenticated
                ? t(
                    "Analysed on Ankur's own server, with no paid AI service. Your photo is saved in your account history; deleting your account removes it.",
                    "অঙ্কুরের নিজস্ব সার্ভারে বিশ্লেষণ, কোনো পেইড AI সেবা ছাড়া। ছবি আপনার অ্যাকাউন্টের ইতিহাসে সংরক্ষিত থাকে; অ্যাকাউন্ট মুছলে ছবিও মুছে যায়।",
                  )
                : t(
                    "Analysed on Ankur's own server, with no paid AI service. Your photo is deleted right after analysis.",
                    "অঙ্কুরের নিজস্ব সার্ভারে বিশ্লেষণ, কোনো পেইড AI সেবা ছাড়া। বিশ্লেষণের পরপরই ছবি মুছে ফেলা হয়।",
                  )
              : t(
                  "Your photo stays in your browser. No AI service is called.",
                  "ছবি আপনার ব্রাউজারেই থাকে। কোনো AI সেবা ব্যবহার হয় না।",
                )}
          </p>
        </section>
        <section className="scan-output" aria-live="polite">
          {busy ? (
            <div className="panel analysis-progress">
              <div className="large-leaf">
                <Leaf size={42} />
              </div>
              <h2>{t("Getting the picture.", "ছবির ধারণা নেওয়া হচ্ছে।")}</h2>
              <p>
                {live
                  ? t(
                      "Running the model on your photo. The result is guidance, not a confirmed diagnosis.",
                      "আপনার ছবিতে মডেল চালানো হচ্ছে। ফলাফল নির্দেশনা মাত্র, নিশ্চিত রোগনির্ণয় নয়।",
                    )
                  : t(
                      "Preparing a demonstration, not a diagnosis.",
                      "নমুনা তৈরি হচ্ছে, রোগনির্ণয় নয়।",
                    )}
              </p>
              {ANALYSIS_STAGES.map((s, i) => (
                <div
                  className={
                    "analysis-stage " +
                    (i <= ANALYSIS_STAGES.indexOf(stage) ? "done" : "")
                  }
                  key={s}
                >
                  <span>
                    {i < ANALYSIS_STAGES.indexOf(stage) ? (
                      <Check size={15} />
                    ) : (
                      i + 1
                    )}
                  </span>
                  {stageLabels[s]}
                </div>
              ))}
            </div>
          ) : result ? (
            <div className="panel result-panel">
              {(() => {
                const reason = result.lowConfidenceReason ?? null;
                const abstained =
                  !!reason && (ABSTAIN_REASONS as readonly string[]).includes(reason);
                const noModel = reason === "unsupported_crop";
                const showScore = !abstained && !noModel;
                const copy = lowConfidenceCopy(result, t);
                const alts = result.alternatives.filter(
                  (a) => a.sampleConfidence > 0,
                );
                return (
                  <>
                    <div className="row between">
                      <h2>
                        {result.isDemo
                          ? t("Your sample result", "আপনার নমুনা ফলাফল")
                          : t("Model analysis result", "মডেল বিশ্লেষণ ফলাফল")}
                      </h2>
                      {result.isDemo ? (
                        <Demo />
                      ) : (
                        <LiveBadge>AI MODEL · {result.model.name}</LiveBadge>
                      )}
                    </div>
                    {result.isFallback && (
                      <div className="notice-soft" role="alert">
                        <AlertTriangle size={18} />
                        <p>
                          {t(
                            "The AI server couldn't be reached, so this is a sample generated in your browser. It did not analyse your photo.",
                            "AI সার্ভারে সংযোগ করা যায়নি, তাই এটি ব্রাউজারে তৈরি একটি নমুনা। এটি আপনার ছবি বিশ্লেষণ করেনি।",
                          )}
                        </p>
                      </div>
                    )}
                    <div className="result-condition">
                      <span className="result-leaf">
                        <Leaf size={30} />
                      </span>
                      <span className="small muted">
                        {result.isDemo
                          ? t("Illustrative condition", "উদাহরণ অবস্থা")
                          : abstained || noModel
                            ? t("Result", "ফলাফল")
                            : t("Most likely condition", "সবচেয়ে সম্ভাব্য অবস্থা")}
                      </span>
                      <h2>{result.condition.name[lang]}</h2>
                      {showScore && (
                        <span className="confidence">
                          {Math.round(result.sampleConfidence * 100)}%{" "}
                          {result.isDemo
                            ? t("sample confidence", "নমুনা কনফিডেন্স")
                            : t("model confidence", "মডেল কনফিডেন্স")}
                        </span>
                      )}
                    </div>
                    {copy && (
                      <div
                        className="caution"
                        style={{ borderColor: "#fbc02d", background: "#fffde7" }}
                      >
                        <AlertTriangle size={20} />
                        <p>{copy}</p>
                      </div>
                    )}
                    {alts.length > 0 && !result.isDemo && (
                      <>
                        <h3>
                          {abstained
                            ? t("Closest matches (not confirmed)", "কাছাকাছি মিল (নিশ্চিত নয়)")
                            : t("Other possibilities", "অন্যান্য সম্ভাবনা")}
                        </h3>
                        <ul className="alt-list">
                          {alts.map((a) => (
                            <li key={a.condition.id}>
                              <span>{a.condition.name[lang]}</span>
                              <strong>{Math.round(a.sampleConfidence * 100)}%</strong>
                            </li>
                          ))}
                        </ul>
                      </>
                    )}
                  </>
                );
              })()}
              <div className="caution">
                <AlertTriangle size={20} />
                <p>
                  {isWithheld(result)
                    ? t(
                        "Guidance only, not a prescription. Consult an authorised agriculture (DAE) officer before applying any chemical.",
                        "এটি শুধু নির্দেশনা, প্রেসক্রিপশন নয়। কোনো রাসায়নিক ব্যবহারের আগে অনুমোদিত কৃষি কর্মকর্তার পরামর্শ নিন।",
                      )
                    : result.safetyNotice
                    ? (lang === "bn"
                        ? "মডেলের ফলাফল প্রাথমিক ধারণা। এটি কোনো রাসায়নিক প্রেসক্রিপশন নয়। কীটনাশক বা সার ব্যবহারের পূর্বে স্থানীয় কৃষি কর্মকর্তার পরামর্শ নিন।"
                        : result.safetyNotice)
                    : t(
                        "Not a confirmed diagnosis. Confidence is illustrative, not measured model accuracy.",
                        "এটি নিশ্চিত রোগনির্ণয় নয়। কনফিডেন্স বাস্তব মডেলের নির্ভুলতা নয়।",
                      )}
                </p>
              </div>
              <h3>{t("What you can observe next", "পরবর্তী পর্যবেক্ষণ")}</h3>
              <ul className="guidance-list">
                {result.guidance.map((g, i) => (
                  <li key={i}>
                    <Check size={17} />
                    {g[lang]}
                  </li>
                ))}
              </ul>
              {live && !result.isDemo && !isWithheld(result) && !!file && !!preview && (
                <section className="evidence" aria-live="polite">
                  {explanation ? (
                    <EvidenceMap src={preview} explanation={explanation} />
                  ) : (
                    <>
                      <button
                        type="button"
                        className="btn"
                        disabled={explainBusy}
                        onClick={() => void showEvidence(result.crop)}
                      >
                        {explainBusy
                          ? t("Looking at the photo…", "ছবি দেখা হচ্ছে…")
                          : t("Show where the model looked", "মডেল কোথায় দেখেছে দেখুন")}
                      </button>
                      <p className="small muted">
                        {t(
                          "Sends your photo to the server once more to build the map. It is not stored.",
                          "মানচিত্র তৈরিতে ছবিটি আরেকবার সার্ভারে পাঠানো হয়। এটি সংরক্ষণ করা হয় না।",
                        )}
                      </p>
                    </>
                  )}
                  {explainError && (
                    <p className="error-text" role="alert">
                      {explainError}
                    </p>
                  )}
                </section>
              )}
              <div className="row" style={{ marginTop: "1rem", marginBottom: "0.5rem", gap: "0.5rem" }}>
                <span className="small muted">{t("Was this analysis helpful?", "এই ফলাফল কি উপযোগী ছিল?")}</span>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "4px 10px", fontSize: "12px", background: feedbackGiven === true ? "#c8e6c9" : undefined }}
                  onClick={() => {
                    void submitScanFeedback(result.id, true);
                    setFeedbackGiven(true);
                    notify(t("Thank you! Feedback saved.", "ধন্যবাদ! আপনার মতামত সংরক্ষিত হয়েছে।"));
                  }}
                >
                  👍 {t("Accurate", "সঠিক")}
                </button>
                <button
                  type="button"
                  className="btn"
                  style={{ padding: "4px 10px", fontSize: "12px", background: feedbackGiven === false ? "#ffcdd2" : undefined }}
                  onClick={() => {
                    void submitScanFeedback(result.id, false);
                    setFeedbackGiven(false);
                    notify(t("Noted. Thank you, this helps us review the model.", "ধন্যবাদ। এটি মডেল পর্যালোচনায় সাহায্য করবে।"));
                  }}
                >
                  👎 {t("Inaccurate", "ভুল")}
                </button>
              </div>
              <Link className="btn" to="/app/advisor">
                {t("Ask the farm advisor", "কৃষি পরামর্শককে জিজ্ঞাসা করুন")}
                <ArrowUpRight size={17} />
              </Link>
              <button
                className="text-button"
                onClick={() => {
                  setFile(undefined);
                  setResult(undefined);
                  setFeedbackGiven(null);
                }}
              >
                <RotateCcw size={15} />
                {t("Check another photo", "অন্য ছবি যাচাই করুন")}
              </button>
            </div>
          ) : (
            <div className="scan-guide">
              <img src="/photos/leaf.webp" alt="Rice leaves covered in dew" />
              <div>
                <h2>
                  {t("Small details.", "ছোট ছোট বিষয়।")}
                  <br />
                  {t("Better understanding.", "আরও ভালো বোঝাপড়া।")}
                </h2>
                <p>
                  {t(
                    "Photograph a single leaf in natural light. Keep it in focus and include both healthy and affected areas.",
                    "প্রাকৃতিক আলোতে একটি পাতার ছবি তুলুন। ছবি স্পষ্ট রাখুন এবং সুস্থ ও আক্রান্ত অংশ অন্তর্ভুক্ত করুন।",
                  )}
                </p>
                <div className="row">
                  <span>
                    <Check size={15} />
                    {t("Natural light", "প্রাকৃতিক আলো")}
                  </span>
                  <span>
                    <Check size={15} />
                    {t("Clear focus", "স্পষ্ট ছবি")}
                  </span>
                </div>
              </div>
            </div>
          )}
          <div className="supported">
            {coverageKnown ? (
              <>
                <h3>
                  {t("What the model can recognise for this crop", "এই ফসলে মডেল যা চিনতে পারে")}
                </h3>
                <div>
                  {cov?.supported && cov.classes.length ? (
                    cov.classes.map((c) => <span key={c.en}>{c[lang]}</span>)
                  ) : (
                    <span>{t("No model for this crop yet", "এই ফসলের জন্য এখনো মডেল নেই")}</span>
                  )}
                </div>
                <small>
                  {t(
                    "Conditions the model currently loaded on the server can report. Anything else shows as “no confident match”.",
                    "সার্ভারে বর্তমানে থাকা মডেল যেসব অবস্থা জানাতে পারে। অন্য কিছু হলে “নিশ্চিত কোনো মিল নেই” দেখাবে।",
                  )}
                </small>
              </>
            ) : (
              <>
                <h3>{t("Demo classes for this crop", "এই ফসলের ডেমো শ্রেণি")}</h3>
                <div>
                  {supportedClasses(crop).map((c) => (
                    <span key={c.en}>{c[lang]}</span>
                  ))}
                </div>
                <small>
                  {live
                    ? t(
                        "The server's model list isn't available right now, so these are sample classes for the demo.",
                        "সার্ভারের মডেল তালিকা এখন পাওয়া যাচ্ছে না, তাই এগুলো ডেমোর নমুনা শ্রেণি।",
                      )
                    : t(
                        "Sample classes for the offline demo. No computer vision model is used in Demo mode.",
                        "অফলাইন ডেমোর নমুনা শ্রেণি। ডেমো মোডে কোনো কম্পিউটার ভিশন মডেল ব্যবহার হয় না।",
                      )}
                </small>
              </>
            )}
          </div>
        </section>
      </div>
      <RecentChecks farm={farm} refreshKey={result?.id} />
    </>
  );
}

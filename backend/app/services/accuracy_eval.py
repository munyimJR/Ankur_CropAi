"""Measure the crop models on a set of labelled photos, honestly.

The multi-crop model's 99.89% is accuracy on PlantVillage's own validation split. This module is how that
number gets replaced by one measured on photos that look like a farmer's: it runs every photo through the
same code path the app uses, then reports

  * how often the model answered at all (coverage) and how often it abstained,
  * how often an answer was right, and how often it was WRONG (the harmful outcome),
  * for photos that are not leaves, how often it wrongly named a disease anyway,
  * all of it with 95% confidence intervals, because a hundred photos cannot support a point estimate.

Labelled photos are either a folder tree  <root>/<crop>/<label>/<photo>  or a CSV with columns
file,crop,label. Labels are condition ids as the app reports them (run with --list-labels), plus the
special labels `healthy` (matches any "healthy" result) and `not_a_leaf` (the model should abstain).
"""
import csv
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

ABSTAIN = "ABSTAIN"
ERROR = "ERROR"
NOT_A_LEAF = "not_a_leaf"
HEALTHY = "healthy"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
# Below this many photos of one kind, a rate says almost nothing; the report says so instead of hiding it.
SMALL_N = 20

_NON_LEAF_ALIASES = {"not_a_leaf", "not_leaf", "non_leaf", "nonleaf", "background", "no_leaf", "not_plant"}


@dataclass(frozen=True)
class Sample:
    path: Path
    crop: str
    truth: str


@dataclass(frozen=True)
class Outcome:
    sample: Sample
    predicted: str  # a condition id, "healthy", ABSTAIN or ERROR
    confidence: float
    reason: Optional[str] = None


def canonical_label(label: str) -> str:
    """Folder and CSV spellings ("Late Blight", "not-a-leaf") to one form."""
    cleaned = re.sub(r"[^a-z0-9]+", "_", (label or "").strip().lower()).strip("_")
    return NOT_A_LEAF if cleaned in _NON_LEAF_ALIASES else cleaned


# ---- reading the labelled set -----------------------------------------------------------------


def collect_samples(root: Path) -> List[Sample]:
    """<root>/<crop>/<label>/<photo>. Anything not shaped like that is ignored, never guessed at."""
    samples: List[Sample] = []
    for photo in sorted(root.glob("*/*/*")):
        if photo.suffix.lower() in IMAGE_SUFFIXES and photo.is_file():
            samples.append(Sample(photo, canonical_label(photo.parent.parent.name), canonical_label(photo.parent.name)))
    return samples


def read_manifest(csv_path: Path) -> List[Sample]:
    samples: List[Sample] = []
    with csv_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = {"file", "crop", "label"} - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"The CSV needs columns file,crop,label (missing: {', '.join(sorted(missing))})")
        for row in reader:
            path = (csv_path.parent / row["file"].strip()).resolve()
            samples.append(Sample(path, canonical_label(row["crop"]), canonical_label(row["label"])))
    return samples


# ---- statistics -------------------------------------------------------------------------------


def wilson(successes: int, total: int, z: float = 1.96) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """(rate, low, high) with a 95% Wilson score interval. All None when there is nothing to measure."""
    if total <= 0:
        return None, None, None
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return p, max(0.0, centre - half), min(1.0, centre + half)


def _rate(successes: int, total: int) -> Dict[str, Any]:
    rate, low, high = wilson(successes, total)
    return {"count": successes, "of": total, "rate": rate, "low": low, "high": high}


def is_correct(outcome: Outcome) -> bool:
    return outcome.predicted == outcome.sample.truth


def verdict(outcome: Outcome) -> str:
    """One plain word per photo, for error analysis: right, wrong, declined (a leaf the model would not
    name), declined_correctly / false_alarm (a non-leaf), or error."""
    if outcome.predicted == ERROR:
        return "error"
    if outcome.sample.truth == NOT_A_LEAF:
        return "declined_correctly" if outcome.predicted == ABSTAIN else "false_alarm"
    if outcome.predicted == ABSTAIN:
        return "declined"
    return "right" if is_correct(outcome) else "wrong"


def _answered(outcome: Outcome) -> bool:
    return outcome.predicted not in (ABSTAIN, ERROR)


# ---- running the model ------------------------------------------------------------------------


def predicted_label(result: Any) -> str:
    """Reduce an app result to one label. Healthy results from any crop count as `healthy`."""
    if getattr(result, "lowConfidence", False):
        return ABSTAIN
    if result.condition.category == "healthy":
        return HEALTHY
    return canonical_label(result.condition.id)


def evaluate(samples: Iterable[Sample], predict: Callable[[Path, str], Any]) -> List[Outcome]:
    """`predict(path, crop)` is the app's own inference call. A photo that fails is recorded, not skipped."""
    outcomes: List[Outcome] = []
    for sample in samples:
        try:
            result = predict(sample.path, sample.crop)
        except Exception as exc:  # one unreadable photo must not hide the other 199
            outcomes.append(Outcome(sample, ERROR, 0.0, type(exc).__name__))
            continue
        outcomes.append(Outcome(
            sample,
            predicted_label(result),
            float(result.sampleConfidence),
            getattr(result, "lowConfidenceReason", None),
        ))
    return outcomes


# ---- the report -------------------------------------------------------------------------------


def summarize(outcomes: List[Outcome]) -> Dict[str, Any]:
    scored = [o for o in outcomes if o.predicted != ERROR]
    errors = len(outcomes) - len(scored)
    leaves = [o for o in scored if o.sample.truth != NOT_A_LEAF]
    non_leaves = [o for o in scored if o.sample.truth == NOT_A_LEAF]

    answered = [o for o in leaves if _answered(o)]
    right = [o for o in answered if is_correct(o)]
    wrong = [o for o in answered if not is_correct(o)]
    abstained = [o for o in leaves if o.predicted == ABSTAIN]

    def block(group: List[Outcome]) -> Dict[str, Any]:
        ans = [o for o in group if _answered(o)]
        ok = [o for o in ans if is_correct(o)]
        return {
            "photos": len(group),
            "coverage": _rate(len(ans), len(group)),
            "abstained": _rate(len(group) - len(ans), len(group)),
            "accuracyWhenAnswered": _rate(len(ok), len(ans)),
            "wrongAnswerRate": _rate(len(ans) - len(ok), len(group)),
            "smallSample": len(group) < SMALL_N,
        }

    per_crop: Dict[str, Any] = {}
    for crop in sorted({o.sample.crop for o in leaves}):
        per_crop[crop] = block([o for o in leaves if o.sample.crop == crop])

    per_class: Dict[str, Any] = {}
    for truth in sorted({(o.sample.crop, o.sample.truth) for o in leaves}):
        group = [o for o in leaves if (o.sample.crop, o.sample.truth) == truth]
        recall_hits = [o for o in group if is_correct(o)]
        confused = Counter(o.predicted for o in group if _answered(o) and not is_correct(o))
        per_class[f"{truth[0]}/{truth[1]}"] = {
            "photos": len(group),
            "recall": _rate(len(recall_hits), len(group)),
            "abstained": _rate(sum(o.predicted == ABSTAIN for o in group), len(group)),
            "mostConfusedWith": confused.most_common(1)[0][0] if confused else None,
            "smallSample": len(group) < SMALL_N,
        }

    said = Counter((o.sample.crop, o.predicted) for o in leaves + non_leaves if _answered(o))
    said_right = Counter((o.sample.crop, o.predicted) for o in leaves if _answered(o) and is_correct(o))
    precision = {
        f"{crop}/{label}": _rate(said_right[(crop, label)], total)
        for (crop, label), total in sorted(said.items())
    }

    confusion: Dict[str, Dict[str, int]] = defaultdict(dict)
    for o in scored:
        row = confusion[f"{o.sample.crop}/{o.sample.truth}"]
        row[o.predicted] = row.get(o.predicted, 0) + 1

    return {
        "photos": len(outcomes),
        "failedToRun": errors,
        "overall": block(leaves) if leaves else None,
        "perCrop": per_crop,
        "perClass": per_class,
        "precisionByAnswer": precision,
        "notALeaf": (
            {
                "photos": len(non_leaves),
                "wronglyNamedADisease": _rate(sum(_answered(o) for o in non_leaves), len(non_leaves)),
                "smallSample": len(non_leaves) < SMALL_N,
            }
            if non_leaves
            else None
        ),
        "confusion": {k: dict(v) for k, v in sorted(confusion.items())},
        "counts": {
            "answeredRight": len(right),
            "answeredWrong": len(wrong),
            "abstained": len(abstained),
        },
    }


def _pct(rate: Dict[str, Any]) -> str:
    if rate["rate"] is None:
        return "n/a"
    return f"{rate['rate'] * 100:.0f}% ({rate['low'] * 100:.0f}–{rate['high'] * 100:.0f}%)  [{rate['count']}/{rate['of']}]"


def render_markdown(report: Dict[str, Any], *, source: str, collected: str = "") -> str:
    """A short, plain report with its caveats attached, ready to paste into the README or a slide."""
    lines = [
        "# Measured accuracy on labelled photos",
        "",
        f"**Photo set:** {source}",
    ]
    if collected:
        lines.append(f"**How the photos were collected and labelled:** {collected}")
    lines += [
        f"**Photos run:** {report['photos']}"
        + (f" ({report['failedToRun']} could not be run and are excluded)" if report["failedToRun"] else ""),
        "",
        "Rates show the observed share with a 95% confidence interval in brackets, then the counts. "
        "Wide intervals mean there are too few photos to say much.",
        "",
    ]
    overall = report["overall"]
    if overall:
        lines += [
            "## Overall (photos of real leaves)",
            "",
            "| Measure | Result |",
            "| --- | --- |",
            f"| Model gave an answer (coverage) | {_pct(overall['coverage'])} |",
            f"| Model declined to answer | {_pct(overall['abstained'])} |",
            f"| Right, when it answered | {_pct(overall['accuracyWhenAnswered'])} |",
            f"| **Wrong answer** (share of all photos) | {_pct(overall['wrongAnswerRate'])} |",
            "",
        ]
        if overall["smallSample"]:
            lines += [f"> Only {overall['photos']} leaf photos: treat these as a rough indication, not a result.", ""]
    if report["notALeaf"]:
        nl = report["notALeaf"]
        lines += [
            "## Photos that are not leaves",
            "",
            f"The model named a disease or \"healthy\" for {_pct(nl['wronglyNamedADisease'])} of {nl['photos']} "
            "non-leaf photos (it should decline to answer).",
            "",
        ]
        if nl["smallSample"]:
            lines += [f"> Only {nl['photos']} non-leaf photos: too few to rely on.", ""]
    if report["perCrop"]:
        lines += ["## By crop", "", "| Crop | Photos | Coverage | Right when answered | Wrong answer |", "| --- | --- | --- | --- | --- |"]
        for crop, b in report["perCrop"].items():
            flag = " *(few photos)*" if b["smallSample"] else ""
            lines.append(
                f"| {crop}{flag} | {b['photos']} | {_pct(b['coverage'])} | {_pct(b['accuracyWhenAnswered'])} | {_pct(b['wrongAnswerRate'])} |"
            )
        lines.append("")
    if report["perClass"]:
        lines += ["## By condition", "", "| Crop / condition | Photos | Found (recall) | Declined | Most confused with |", "| --- | --- | --- | --- | --- |"]
        for name, c in report["perClass"].items():
            flag = " *(few photos)*" if c["smallSample"] else ""
            lines.append(
                f"| {name}{flag} | {c['photos']} | {_pct(c['recall'])} | {_pct(c['abstained'])} | {c['mostConfusedWith'] or '-'} |"
            )
        lines.append("")
    lines += [
        "## What this does not show",
        "",
        "- It measures only the photos in this set. Unless they were taken in real fields by farmers, it is not a "
        "field trial, and it says nothing about crops or conditions the set does not contain.",
        "- A model that abstains often can look accurate when answered; read coverage and the wrong-answer rate together.",
        "",
    ]
    return "\n".join(lines)

"""Score the crop models on labelled photos. See app/services/accuracy_eval.py for what is reported.

  python scripts/evaluate_photos.py --list-labels
  python scripts/evaluate_photos.py --photos D:/my_photos --source "100 rice photos from Bogura, labelled by X" \
         --collected "taken in the field on phones, labelled by an extension officer" --out ../docs/ACCURACY.md

Run it from the backend folder (so the models in models_weights/ are found).
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services import accuracy_eval  # noqa: E402


def list_labels() -> int:
    from app.services.inference_service import CROP_NAMES, format_condition_details, inference_engine

    print("Folder / CSV labels the app can report, per crop (plus 'healthy' and 'not_a_leaf'):\n")
    for crop in CROP_NAMES:
        _model_id, session = inference_engine.model_for_crop(crop)
        if session is None:
            print(f"{crop}: no model")
            continue
        ids = sorted({accuracy_eval.canonical_label(format_condition_details(raw, crop)["id"]) for raw in session.labels.values()})
        # The multi-crop model knows 38 classes across 14 crops; show the ones for this crop.
        token = {"maize": "corn"}.get(crop, crop)
        mine = [i for i in ids if token in i] or ids
        print(f"{crop}: {', '.join(mine)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list-labels", action="store_true", help="print the labels the models can report and exit")
    parser.add_argument("--photos", type=Path, help="folder laid out as <crop>/<label>/<photo>")
    parser.add_argument("--manifest", type=Path, help="CSV with columns file,crop,label (instead of --photos)")
    parser.add_argument("--source", default="", help="what the photo set is (required, it goes in the report)")
    parser.add_argument("--collected", default="", help="how the photos were taken and labelled")
    parser.add_argument("--out", type=Path, help="write the Markdown report here (default: print it)")
    parser.add_argument("--json", type=Path, dest="json_out", help="also write the full numbers as JSON")
    parser.add_argument("--details", type=Path, help="also write one CSV row per photo, for error analysis")
    args = parser.parse_args()

    if args.list_labels:
        return list_labels()
    if bool(args.photos) == bool(args.manifest):
        parser.error("give exactly one of --photos or --manifest")
    if not args.source.strip():
        parser.error("--source is required: a report without its photo set described is not worth keeping")

    samples = accuracy_eval.read_manifest(args.manifest) if args.manifest else accuracy_eval.collect_samples(args.photos)
    if not samples:
        print("No labelled photos found. Expected <crop>/<label>/<photo.jpg> under --photos.", file=sys.stderr)
        return 2

    from app.services.inference_service import ModelUnavailableError, inference_engine

    try:
        outcomes = accuracy_eval.evaluate(samples, lambda path, crop: inference_engine.predict(path, crop=crop))
    except ModelUnavailableError as exc:
        print(f"The model is not available: {exc}", file=sys.stderr)
        return 3
    if outcomes and all(o.predicted == accuracy_eval.ERROR for o in outcomes):
        print("Every photo failed to run. Is the model loaded (git lfs pull) and are the photos readable?", file=sys.stderr)
        return 3

    report = accuracy_eval.summarize(outcomes)
    markdown = accuracy_eval.render_markdown(report, source=args.source.strip(), collected=args.collected.strip())
    if args.out:
        args.out.write_text(markdown, encoding="utf-8")
        print(f"Report written to {args.out}")
    else:
        print(markdown)
    if args.json_out:
        args.json_out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.details:
        with args.details.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["file", "crop", "truth", "predicted", "confidence", "reason", "verdict"])
            for o in outcomes:
                writer.writerow([o.sample.path, o.sample.crop, o.sample.truth, o.predicted, f"{o.confidence:.3f}",
                                 o.reason or "", accuracy_eval.verdict(o)])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

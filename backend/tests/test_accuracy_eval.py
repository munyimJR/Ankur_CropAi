"""The accuracy-measurement tool: its statistics, its folder reader, and its report."""
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.services import accuracy_eval as ev
from app.services.accuracy_eval import ABSTAIN, ERROR, HEALTHY, NOT_A_LEAF, Outcome, Sample

BACKEND = Path(__file__).resolve().parent.parent


def result(condition_id="rice_blast", category="fungal", low=False, confidence=0.9, reason=None):
    return SimpleNamespace(
        lowConfidence=low,
        condition=SimpleNamespace(id=condition_id, category=category),
        sampleConfidence=confidence,
        lowConfidenceReason=reason,
    )


def out(crop, truth, predicted, confidence=0.9):
    return Outcome(Sample(Path(f"{crop}_{truth}.jpg"), crop, truth), predicted, confidence)


# ---- confidence intervals ----------------------------------------------------------------------


def test_wilson_interval_matches_known_values():
    assert ev.wilson(0, 0) == (None, None, None)
    rate, low, high = ev.wilson(50, 100)
    assert rate == 0.5 and low == pytest.approx(0.404, abs=0.002) and high == pytest.approx(0.596, abs=0.002)
    # Zero errors in ten still leaves a wide interval: ten photos prove very little.
    rate, low, high = ev.wilson(10, 10)
    assert rate == 1.0 and high == 1.0 and low == pytest.approx(0.722, abs=0.002)
    rate, low, high = ev.wilson(0, 10)
    assert rate == 0.0 and low == 0.0 and high == pytest.approx(0.278, abs=0.002)


def test_interval_narrows_with_more_photos():
    _, low10, high10 = ev.wilson(9, 10)
    _, low200, high200 = ev.wilson(180, 200)
    assert (high200 - low200) < (high10 - low10) / 3


# ---- labels and the reader ---------------------------------------------------------------------


def test_labels_are_normalised_and_non_leaf_spellings_collapse():
    assert ev.canonical_label(" Late Blight ") == "late_blight"
    assert ev.canonical_label("Rice") == "rice"
    for spelling in ("not-a-leaf", "Not A Leaf", "background", "non_leaf"):
        assert ev.canonical_label(spelling) == NOT_A_LEAF


def test_collect_samples_reads_crop_label_photo_and_ignores_the_rest(tmp_path):
    (tmp_path / "rice" / "rice_blast").mkdir(parents=True)
    (tmp_path / "rice" / "Not A Leaf").mkdir(parents=True)
    (tmp_path / "rice" / "rice_blast" / "a.jpg").write_bytes(b"x")
    (tmp_path / "rice" / "rice_blast" / "notes.txt").write_text("not a photo")
    (tmp_path / "rice" / "Not A Leaf" / "b.PNG").write_bytes(b"x")
    (tmp_path / "stray.jpg").write_bytes(b"x")  # wrong depth: no crop, no label, so never guessed at
    samples = ev.collect_samples(tmp_path)
    assert {(s.crop, s.truth, s.path.name) for s in samples} == {
        ("rice", "rice_blast", "a.jpg"),
        ("rice", NOT_A_LEAF, "b.PNG"),
    }


def test_manifest_is_read_relative_to_the_csv_and_needs_its_columns(tmp_path):
    (tmp_path / "labels.csv").write_text("file,crop,label\nimg/1.jpg,Potato,Late Blight\n", encoding="utf-8")
    [sample] = ev.read_manifest(tmp_path / "labels.csv")
    assert sample.crop == "potato" and sample.truth == "late_blight"
    assert sample.path == (tmp_path / "img" / "1.jpg").resolve()

    (tmp_path / "bad.csv").write_text("file,crop\nx.jpg,rice\n", encoding="utf-8")
    with pytest.raises(ValueError, match="label"):
        ev.read_manifest(tmp_path / "bad.csv")


# ---- running the model -------------------------------------------------------------------------


def test_predicted_label_reduces_results_to_one_label():
    assert ev.predicted_label(result(low=True)) == ABSTAIN
    assert ev.predicted_label(result("crop_healthy", "healthy")) == HEALTHY
    assert ev.predicted_label(result("potato_late_blight", "fungal")) == "potato_late_blight"


def test_a_photo_that_fails_is_recorded_and_the_rest_still_run():
    samples = [Sample(Path("a.jpg"), "rice", "rice_blast"), Sample(Path("b.jpg"), "rice", "rice_blast")]

    def predict(path, crop):
        if path.name == "a.jpg":
            raise OSError("cannot identify image file")
        return result()

    outcomes = ev.evaluate(samples, predict)
    assert [o.predicted for o in outcomes] == [ERROR, "rice_blast"]
    assert outcomes[0].reason == "OSError"


# ---- the numbers -------------------------------------------------------------------------------


def _rice_set():
    # 10 blast leaves: 6 right, 2 called healthy, 2 declined. 5 non-leaf photos: 2 wrongly named a disease.
    outcomes = [out("rice", "rice_blast", "rice_blast")] * 6
    outcomes += [out("rice", "rice_blast", HEALTHY)] * 2
    outcomes += [out("rice", "rice_blast", ABSTAIN)] * 2
    outcomes += [out("rice", NOT_A_LEAF, "rice_blast")] * 2
    outcomes += [out("rice", NOT_A_LEAF, ABSTAIN)] * 3
    return outcomes


def test_summary_separates_coverage_accuracy_and_the_harmful_wrong_answers():
    report = ev.summarize(_rice_set())
    overall = report["overall"]
    assert overall["photos"] == 10
    assert (overall["coverage"]["count"], overall["coverage"]["of"]) == (8, 10)
    assert (overall["accuracyWhenAnswered"]["count"], overall["accuracyWhenAnswered"]["of"]) == (6, 8)
    assert (overall["wrongAnswerRate"]["count"], overall["wrongAnswerRate"]["of"]) == (2, 10)
    assert overall["abstained"]["count"] == 2

    blast = report["perClass"]["rice/rice_blast"]
    assert blast["recall"]["count"] == 6 and blast["mostConfusedWith"] == HEALTHY

    leaf_less = report["notALeaf"]
    assert (leaf_less["wronglyNamedADisease"]["count"], leaf_less["wronglyNamedADisease"]["of"]) == (2, 5)
    assert report["counts"] == {"answeredRight": 6, "answeredWrong": 2, "abstained": 2}


def test_precision_counts_every_time_the_model_said_a_label_including_on_non_leaves():
    precision = ev.summarize(_rice_set())["precisionByAnswer"]
    # It said "rice_blast" 8 times (6 on blast leaves, 2 on non-leaves); only 6 were right.
    assert (precision["rice/rice_blast"]["count"], precision["rice/rice_blast"]["of"]) == (6, 8)
    assert (precision["rice/healthy"]["count"], precision["rice/healthy"]["of"]) == (0, 2)


def test_photos_that_could_not_run_are_left_out_of_the_rates():
    outcomes = _rice_set() + [out("rice", "rice_blast", ERROR)] * 4
    report = ev.summarize(outcomes)
    assert report["failedToRun"] == 4
    assert report["overall"]["photos"] == 10


def test_healthy_leaves_are_correct_when_any_healthy_result_comes_back():
    report = ev.summarize([out("potato", HEALTHY, HEALTHY)] * 3 + [out("potato", HEALTHY, "potato_late_blight")])
    assert report["perClass"]["potato/healthy"]["recall"]["count"] == 3


def test_an_empty_or_leafless_set_does_not_crash():
    assert ev.summarize([])["overall"] is None
    only_non_leaves = ev.summarize([out("rice", NOT_A_LEAF, ABSTAIN)])
    assert only_non_leaves["overall"] is None and only_non_leaves["notALeaf"]["photos"] == 1


def test_small_groups_are_flagged_rather_than_trusted():
    report = ev.summarize(_rice_set())
    assert report["overall"]["smallSample"] is True
    assert report["perCrop"]["rice"]["smallSample"] is True
    big = ev.summarize([out("rice", "rice_blast", "rice_blast")] * 60)
    assert big["overall"]["smallSample"] is False


def test_each_photo_gets_a_plain_verdict():
    assert ev.verdict(out("rice", "rice_blast", "rice_blast")) == "right"
    assert ev.verdict(out("rice", "rice_blast", HEALTHY)) == "wrong"
    assert ev.verdict(out("rice", "rice_blast", ABSTAIN)) == "declined"
    assert ev.verdict(out("rice", NOT_A_LEAF, ABSTAIN)) == "declined_correctly"
    assert ev.verdict(out("rice", NOT_A_LEAF, "rice_blast")) == "false_alarm"
    assert ev.verdict(out("rice", "rice_blast", ERROR)) == "error"


# ---- the report --------------------------------------------------------------------------------


def test_report_states_its_source_its_intervals_and_its_limits():
    text = ev.render_markdown(ev.summarize(_rice_set()), source="15 test photos from the unit tests", collected="synthetic")
    assert "15 test photos from the unit tests" in text
    assert "How the photos were collected" in text
    assert "Wrong answer" in text
    assert "95% confidence interval" in text
    assert "[2/10]" in text and "rice/rice_blast" in text
    assert "few photos" in text  # small groups are called out
    assert "does not show" in text and "not a field trial" in text


def test_report_handles_an_empty_run():
    text = ev.render_markdown(ev.summarize([]), source="nothing")
    assert "Photos run:** 0" in text


# ---- the command line --------------------------------------------------------------------------


def _cli(*args):
    return subprocess.run(
        [sys.executable, str(BACKEND / "scripts" / "evaluate_photos.py"), *args],
        capture_output=True, text=True, cwd=BACKEND, timeout=120,
    )


def test_cli_refuses_a_report_without_a_described_photo_set(tmp_path):
    proc = _cli("--photos", str(tmp_path))
    assert proc.returncode == 2 and "--source is required" in proc.stderr


def test_cli_needs_exactly_one_source_of_photos(tmp_path):
    assert _cli("--source", "x").returncode == 2
    assert _cli("--source", "x", "--photos", str(tmp_path), "--manifest", str(tmp_path / "m.csv")).returncode == 2


def test_cli_says_so_when_there_are_no_labelled_photos(tmp_path):
    proc = _cli("--photos", str(tmp_path), "--source", "an empty folder")
    assert proc.returncode == 2 and "No labelled photos found" in proc.stderr

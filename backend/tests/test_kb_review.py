"""Agronomist sign-off: it must be attributable, tied to the exact wording, and shown honestly."""
import asyncio
import json
import shutil
import sys
from pathlib import Path

import pytest

from app.services import advisory_retrieval
from app.services.advisory_retrieval import load_knowledge_base
from app.services.advisory_service import (
    UNVERIFIED_SOURCE_PREFIX,
    advisory_service,
    content_fingerprint,
    is_reviewed,
    reviewers_of,
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import kb_review  # noqa: E402

from conftest import API  # noqa: E402

REVIEWER = "Dr A. Rahman, agronomist, BRRI"
WATER_SOURCE = "Bangladesh Rice Research Institute (BRRI) Factsheet: Water Management"


@pytest.fixture
def kb_file(tmp_path, monkeypatch):
    """A private copy of the real knowledge base, so tests can sign things off without touching the repo."""
    copy = tmp_path / "advisory_kb.json"
    shutil.copy(advisory_retrieval.KB_PATH, copy)
    monkeypatch.setattr(advisory_retrieval, "KB_PATH", copy)
    monkeypatch.setattr(kb_review, "KB_PATH", copy)
    load_knowledge_base.cache_clear()
    yield copy
    load_knowledge_base.cache_clear()


def run(*argv):
    return kb_review.main(list(argv))


def entry(kb_file, entry_id):
    return next(e for e in json.loads(kb_file.read_text(encoding="utf-8"))["entries"] if e["id"] == entry_id)


def ask(query, **kw):
    return asyncio.run(advisory_service.answer(query, lang=kw.pop("lang", "en"), **kw))


# ---- the shipped knowledge base ---------------------------------------------------------------


def test_nothing_in_the_shipped_knowledge_base_claims_a_review_it_cannot_back_up():
    for e in json.loads(advisory_retrieval.KB_PATH.read_text(encoding="utf-8"))["entries"]:
        if e.get("reviewed"):
            assert is_reviewed(e), f"{e['id']} says reviewed but has no matching reviewer sign-off"


# ---- what counts as reviewed ------------------------------------------------------------------


def test_a_bare_reviewed_flag_does_not_count(kb_file):
    e = entry(kb_file, "soil")
    assert is_reviewed({**e, "reviewed": True}) is False
    assert is_reviewed({**e, "reviewed": True, "reviewed_by": "Someone"}) is False  # no fingerprint
    assert is_reviewed({**e, "reviewed": True, "reviewed_by": "  ", "reviewed_hash": content_fingerprint(e)}) is False


def test_approving_records_who_when_and_a_fingerprint_of_the_wording(kb_file):
    assert run("approve", "water_awd", "--by", REVIEWER, "--on", "2026-12-01") == 0
    e = entry(kb_file, "water_awd")
    assert e["reviewed"] is True and e["reviewed_by"] == REVIEWER and e["reviewed_on"] == "2026-12-01"
    assert e["reviewed_hash"] == content_fingerprint(e)
    assert is_reviewed(e)
    assert is_reviewed(entry(kb_file, "soil")) is False  # nothing else was touched


def test_approval_needs_a_named_reviewer_and_a_real_entry(kb_file):
    with pytest.raises(SystemExit):
        run("approve", "soil", "--by", "   ")
    with pytest.raises(SystemExit, match="No entry"):
        run("approve", "not_a_topic", "--by", REVIEWER)


def test_editing_the_advice_after_sign_off_lapses_it_but_tuning_keywords_does_not(kb_file):
    run("approve", "soil", "--by", REVIEWER)
    data = json.loads(kb_file.read_text(encoding="utf-8"))
    soil = next(e for e in data["entries"] if e["id"] == "soil")

    soil["keywords"].append("mati")
    soil["follow_ups"]["en"].append("Anything else about soil?")
    kb_file.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    assert is_reviewed(entry(kb_file, "soil")) is True

    soil["body"]["en"] += " Also, add lime."
    kb_file.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    assert is_reviewed(entry(kb_file, "soil")) is False
    assert "LAPSED" in kb_review.status_line(entry(kb_file, "soil"))


# ---- what farmers and the API see -------------------------------------------------------------


def test_status_counts_only_signed_off_entries_and_names_the_reviewers(kb_file):
    before = advisory_service.status()
    assert before.reviewed is False and before.reviewedEntries == 0 and before.reviewers == []

    run("approve", "water_awd", "--by", REVIEWER)
    load_knowledge_base.cache_clear()
    after = advisory_service.status()
    assert after.reviewedEntries == 1 and after.reviewers == [REVIEWER]
    assert after.reviewed is False  # one of ten is not "the knowledge base is reviewed"

    every = [e["id"] for e in json.loads(kb_file.read_text(encoding="utf-8"))["entries"]]
    run("approve", *every, "--by", REVIEWER)
    load_knowledge_base.cache_clear()
    assert advisory_service.status().reviewed is True


def test_an_answer_is_marked_reviewed_only_when_what_it_rests_on_was(kb_file):
    run("approve", "water_awd", "--by", REVIEWER)
    load_knowledge_base.cache_clear()

    water = ask("How can I save irrigation water in paddy?")
    assert water.topic == "water_awd" and water.reviewed is True and water.reviewedBy == [REVIEWER]

    other = ask("How do I manage brown planthopper?")
    assert other.topic != "water_awd" and other.reviewed is False and other.reviewedBy == []

    nothing = ask("What is the price of Bitcoin?")
    assert nothing.matched is False and nothing.reviewed is False


def test_status_endpoint_exposes_the_review_fields(client, kb_file):
    run("approve", "water_awd", "--by", REVIEWER)
    load_knowledge_base.cache_clear()
    body = client.get(f"{API}/advisor/status").json()
    assert body["reviewedEntries"] == 1 and body["reviewers"] == [REVIEWER] and body["reviewed"] is False


def test_reviewers_of_needs_every_entry_signed_off(kb_file):
    run("approve", "water_awd", "--by", REVIEWER)
    water, soil = entry(kb_file, "water_awd"), entry(kb_file, "soil")
    assert reviewers_of([water]) == [REVIEWER]
    assert reviewers_of([water, soil]) == []
    assert reviewers_of([]) == []


# ---- sources ----------------------------------------------------------------------------------


def test_only_sources_a_reviewer_checked_lose_the_not_verified_label(kb_file):
    run("approve", "water_awd", "--by", REVIEWER, "--verified-source", WATER_SOURCE)
    load_knowledge_base.cache_clear()
    citations = ask("How can I save irrigation water in paddy?").sourceCitations
    assert WATER_SOURCE in citations  # shown plainly
    assert any(c.startswith(UNVERIFIED_SOURCE_PREFIX) for c in citations)  # the unchecked one still is not
    assert f"{UNVERIFIED_SOURCE_PREFIX}{WATER_SOURCE}" not in citations


def test_a_verified_source_must_be_one_the_entry_actually_lists(kb_file):
    with pytest.raises(SystemExit, match="not one of"):
        run("approve", "water_awd", "--by", REVIEWER, "--verified-source", "A made-up report")
    assert entry(kb_file, "water_awd")["reviewed"] is False  # nothing was written


# ---- revoking, formatting, and the review packet ----------------------------------------------


@pytest.mark.parametrize("crlf", [False, True])
def test_revoking_restores_the_file_exactly_whatever_its_line_endings(kb_file, crlf):
    lf_bytes = kb_file.read_bytes().replace(b"\r\n", b"\n")
    kb_file.write_bytes(lf_bytes.replace(b"\n", b"\r\n") if crlf else lf_bytes)
    original = kb_file.read_bytes()
    source = entry(kb_file, "water_awd")["sources"][0]
    run("approve", "water_awd", "--by", REVIEWER, "--verified-source", source)
    assert kb_file.read_bytes() != original
    assert (b"\r\n" in kb_file.read_bytes()) == crlf  # the file's own line endings are kept
    run("revoke", "water_awd")
    e = entry(kb_file, "water_awd")
    assert e["reviewed"] is False and "reviewed_by" not in e and "reviewed_hash" not in e
    # `verified_sources` is a record of what was checked, so revoking keeps it. Drop it to compare.
    data = json.loads(kb_file.read_bytes().decode("utf-8"))
    next(x for x in data["entries"] if x["id"] == "water_awd").pop("verified_sources")
    kb_review.save(data)
    assert kb_file.read_bytes() == original


def test_approving_does_not_reformat_the_rest_of_the_file(kb_file):
    run("approve", "soil", "--by", REVIEWER)
    lines_before = advisory_retrieval.KB_PATH.read_text(encoding="utf-8").splitlines()
    assert lines_before[0] == "{" and lines_before[1].startswith(' "_note"')  # still one-space indent


def test_status_command_lists_every_entry(kb_file, capsys):
    run("approve", "soil", "--by", REVIEWER)
    capsys.readouterr()  # drop the "approved soil" line
    assert run("status") == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "1 of 10 entries reviewed."
    assert f"reviewed by {REVIEWER}" in out and "water_awd" in out


def test_packet_gives_a_reviewer_both_languages_the_sources_and_a_decision(kb_file, tmp_path):
    target = tmp_path / "packet.md"
    run("packet", "--out", str(target), "--only", "water_awd")
    text = target.read_text(encoding="utf-8")
    water = entry(kb_file, "water_awd")
    assert water["body"]["en"] in text and water["body"]["bn"] in text
    assert f"- [ ] {WATER_SOURCE}" in text
    assert "Correct as written" in text and "Not safe or not correct" in text
    assert content_fingerprint(water) in text
    assert "## soil" not in text  # --only


def test_packet_can_skip_what_is_already_reviewed(kb_file, tmp_path):
    run("approve", "soil", "--by", REVIEWER)
    target = tmp_path / "packet.md"
    run("packet", "--out", str(target), "--unreviewed")
    text = target.read_text(encoding="utf-8")
    assert "## soil" not in text and "## water_awd" in text

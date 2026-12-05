"""The activity feed: real events only, private to the person, newest first, bounded."""
import io
from datetime import datetime

from PIL import Image

from app.database import SessionLocal
from app.models.observation import ActivityLog
from app.models.user import User
from app.schemas.crop_scan import CropAnalysisResultOut
from app.services.activity import MAX_PER_USER, record_activity
from app.services.scan_records import scan_activity_text

from conftest import API


def _feed(client, headers, **params):
    r = client.get(f"{API}/activity", headers=headers, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (128, 128), color=(40, 140, 60)).save(buf, format="JPEG")
    return buf.getvalue()


def test_the_feed_needs_a_signed_in_person(client):
    assert client.get(f"{API}/activity").status_code == 401


def test_a_new_account_has_an_empty_feed_not_a_made_up_one(client, make_user):
    headers, _ = make_user()
    assert _feed(client, headers) == []


def test_what_you_do_appears_newest_first(client, make_user, make_farm):
    headers, _ = make_user()
    farm = make_farm(headers, name="East Plot")
    note = {"date": "2026-07-20", "kind": "note", "title_en": "Weeded", "title_bn": "আগাছা"}
    assert client.post(f"{API}/farms/{farm['id']}/observations", headers=headers, json=note).status_code == 201
    scan = client.post(
        f"{API}/crop-scans", headers=headers, data={"crop": "rice", "farm_id": farm["id"]},
        files={"image": ("leaf.jpg", _jpeg(), "image/jpeg")},
    )
    assert scan.status_code == 200, scan.text
    assert client.post(f"{API}/advisor/ask", headers=headers, json={"query": "How can I save irrigation water?"}).status_code == 200

    feed = _feed(client, headers)
    assert [item["kind"] for item in feed] == ["advisor", "scan", "note", "farm"]
    by_kind = {item["kind"]: item for item in feed}
    assert by_kind["farm"]["text"]["en"] == "Added field “East Plot”"
    assert by_kind["note"]["text"]["en"] == "Observation added to East Plot"
    assert by_kind["scan"]["text"]["en"].startswith("Crop check:")
    assert by_kind["advisor"]["text"]["en"] == "Asked the farm advisor a question"
    assert all(item["text"]["bn"] for item in feed)
    assert by_kind["scan"]["farmId"] == farm["id"]


def test_the_advisor_question_itself_is_never_stored_in_the_feed(client, make_user):
    headers, _ = make_user()
    secret = "my neighbour Rahim's field has blast"
    assert client.post(f"{API}/advisor/ask", headers=headers, json={"query": secret}).status_code == 200
    assert secret not in str(_feed(client, headers))


def test_a_guest_leaves_no_trace_in_anyones_feed(client):
    with SessionLocal() as db:
        before = db.query(ActivityLog).count()
    assert client.post(f"{API}/advisor/ask", json={"query": "How can I save irrigation water?"}).status_code == 200
    with SessionLocal() as db:
        assert db.query(ActivityLog).count() == before


def test_nobody_sees_anyone_elses_activity(client, make_user, make_farm):
    mine, _ = make_user()
    theirs, _ = make_user()
    make_farm(mine, name="Mine Only")
    assert [i["text"]["en"] for i in _feed(client, mine)] == ["Added field “Mine Only”"]
    assert _feed(client, theirs) == []


def test_times_are_utc_with_an_offset_so_every_browser_agrees(client, make_user, make_farm):
    headers, _ = make_user()
    make_farm(headers)
    at = _feed(client, headers)[0]["at"]
    parsed = datetime.fromisoformat(at)
    assert parsed.tzinfo is not None and parsed.utcoffset().total_seconds() == 0
    assert abs((datetime.now(parsed.tzinfo) - parsed).total_seconds()) < 120


def test_limit_is_bounded_and_respected(client, make_user, make_farm):
    headers, _ = make_user()
    for i in range(4):
        make_farm(headers, name=f"Plot {i}")
    assert len(_feed(client, headers, limit=2)) == 2
    assert client.get(f"{API}/activity", headers=headers, params={"limit": 0}).status_code == 422
    assert client.get(f"{API}/activity", headers=headers, params={"limit": 51}).status_code == 422


def test_the_feed_is_trimmed_so_it_cannot_grow_without_bound(client, make_user):
    headers, user = make_user()
    with SessionLocal() as db:
        for i in range(MAX_PER_USER + 5):
            record_activity(db, user_id=user["id"], kind="note", text_en=f"event {i}", text_bn=f"ঘটনা {i}")
        db.commit()
        rows = db.query(ActivityLog).filter(ActivityLog.user_id == user["id"]).count()
    assert rows == MAX_PER_USER
    newest = _feed(client, headers, limit=1)[0]["text"]["en"]
    assert newest == f"event {MAX_PER_USER + 4}"  # it is the oldest that go


def test_long_text_is_shortened_to_fit_rather_than_failing(client, make_user):
    headers, user = make_user()
    with SessionLocal() as db:
        record_activity(db, user_id=user["id"], kind="farm", text_en="x" * 400, text_bn="y" * 400)
        db.commit()
    item = _feed(client, headers)[0]
    assert len(item["text"]["en"]) == 255 and item["text"]["en"].endswith("…")


def test_a_flagged_result_is_worded_as_not_a_diagnosis():
    def result(low: bool) -> CropAnalysisResultOut:
        class Name:
            en, bn = "Tomato — Late blight", "টমেটো-এর নাবি ধসা"

        class Condition:
            name = Name()

        class Fake:
            lowConfidence = low
            condition = Condition()

        return Fake()  # only the two fields the helper reads

    assert scan_activity_text(result(True))[0] == "Crop check: no confident diagnosis"
    assert scan_activity_text(result(False))[0] == "Crop check: Tomato — Late blight"


def test_the_demo_farmers_feed_leads_with_the_checks_and_is_all_real_rows(client):
    r = client.post(f"{API}/auth/demo")
    assert r.status_code == 201, r.text
    body = r.json()
    headers = {"Authorization": f"Bearer {body['accessToken']}"}
    feed = _feed(client, headers, limit=10)
    kinds = [item["kind"] for item in feed]
    assert kinds[:2] == ["scan", "scan"], "the most recent entries are the demo checks"
    assert kinds.count("farm") == 3
    # The two potato photos were flagged as a different crop, so the feed must not read as a diagnosis.
    assert all(item["text"]["en"] == "Crop check: no confident diagnosis" for item in feed[:2])
    with SessionLocal() as db:  # clean up this account like the demo tests do
        for user in db.query(User).filter(User.id == body["user"]["id"]).all():
            db.delete(user)
        db.commit()

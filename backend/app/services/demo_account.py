"""One-click "demo farmer": a throwaway account for judges and live demos.

Each click makes a fresh account, so nobody shares state or can spoil it for the next person, and it is
deleted after DEMO_ACCOUNT_TTL_HOURS. The fields and notes are fictional (the same three fields guests
see as samples) and the account is flagged as a demo in the UI. Scan history is never invented: it is
filled only from photos in DEMO_LEAVES_DIR that the real model analyses when the account is made.
"""
import json
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.models.farm import CropCycle, Farm
from app.models.observation import FieldObservation
from app.models.user import Profile, User
from app.security import hash_password
from app.services.accounts import delete_user_and_files
from app.services.activity import record_activity
from app.services.demo_identity import DEMO_EMAIL_DOMAIN
from app.services.farm_access import SAMPLE_FARMS
from app.services.scan_records import save_scan, scan_activity_text

logger = logging.getLogger(__name__)

DEMO_PERSONA_NAME = "Rahima Khatun"

# (days ago, title, Bangla title). Short farmer-diary notes for the first (rice) field.
_NOTES = [
    (2, "Cleared the drainage channel", "নালা পরিষ্কার করলাম"),
    (9, "Weeded the east plot", "পূর্বের জমিতে আগাছা পরিষ্কার করলাম"),
    (16, "Leaves look green and even", "পাতা সবুজ ও সমান দেখাচ্ছে"),
]


def _naive_utc(moment: datetime) -> datetime:
    """The database stores UTC without a zone, so compare like with like."""
    return moment.astimezone(timezone.utc).replace(tzinfo=None) if moment.tzinfo else moment


def _demo_users(db: Session):
    return db.query(User).filter(User.email.endswith("@" + DEMO_EMAIL_DOMAIN), User.role == "farmer")


def purge_demo_accounts(db: Session, now: Optional[datetime] = None) -> int:
    """Delete expired demo accounts, then the oldest ones if the cap would still be exceeded.
    Only accounts with the reserved demo address and the farmer role are ever touched."""
    now = now or datetime.now(timezone.utc)
    cutoff = _naive_utc(now) - timedelta(hours=settings.DEMO_ACCOUNT_TTL_HOURS)
    removed = 0
    for user in _demo_users(db).filter(User.created_at < cutoff).all():
        delete_user_and_files(db, user)
        removed += 1

    # Leave room for the account about to be made.
    live = _demo_users(db).with_entities(func.count(User.id)).scalar() or 0
    overflow = live - (settings.DEMO_MAX_ACCOUNTS - 1)
    if overflow > 0:
        for user in _demo_users(db).order_by(User.created_at.asc()).limit(overflow).all():
            delete_user_and_files(db, user)
            removed += 1
    if removed:
        logger.info("Removed %d demo account(s)", removed)
    return removed


def _seed_scans(db: Session, user: User, farms: List[Farm], now: datetime) -> int:
    """Run the real model over the bundled demo photos and record the results. Skips quietly when
    there are no photos or the models are unavailable: a demo login must never fail because of this."""
    directory: Path = settings.DEMO_LEAVES_DIR
    manifest = directory / "manifest.json"
    if not manifest.is_file():
        return 0
    try:
        entries = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("Demo photo manifest is unreadable; skipping demo scans")
        return 0

    # Imported here: the inference stack is heavy and only needed when there is something to analyse.
    from app.services.inference_service import inference_engine

    saved = 0
    for index, entry in enumerate(entries if isinstance(entries, list) else []):
        try:
            photo = (directory / str(entry["file"])).resolve()
            if directory.resolve() not in photo.parents or not photo.is_file():
                continue  # never read outside the demo folder
            crop = str(entry["crop"])
            farm = next((f for f in farms if f.crop == crop), None)
            result = inference_engine.predict(photo, crop=crop)
            when = _naive_utc(now) - timedelta(days=3 * (index + 1))
            save_scan(
                db,
                result,
                crop=crop,
                user_id=user.id,
                farm_id=farm.id if farm else None,
                image_path="",  # the bundled photo is shared, so it is never attached to the account
                size_bytes=photo.stat().st_size,
                created_at=when,
            )
            # The dashboard's activity feed is where a farmer sees past checks, as for a real scan.
            text_en, text_bn = scan_activity_text(result)
            record_activity(
                db, user_id=user.id, farm_id=farm.id if farm else None, kind="scan",
                text_en=text_en, text_bn=text_bn, created_at=when,
            )
            saved += 1
        except Exception:
            # The analysis happens before anything is added to the session, so there is nothing to roll
            # back here (and rolling back would throw away the account being built).
            logger.exception("Could not add demo scan %s", entry)
    return saved


def create_demo_account(db: Session, now: Optional[datetime] = None) -> User:
    """Create the account with its fields, crop cycles, notes and (if photos are bundled) scans."""
    now = now or datetime.now(timezone.utc)
    user = User(
        email=f"demo-{secrets.token_hex(6)}@{DEMO_EMAIL_DOMAIN}",
        # A random password nobody is told: this account can only be entered through the demo route.
        hashed_password=hash_password(secrets.token_urlsafe(32)),
        role="farmer",
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(Profile(
        user_id=user.id,
        name=DEMO_PERSONA_NAME,
        district_id="bogura",
        area_unit="acre",
        weather_alerts=True,
        simulate_errors=False,
    ))

    farms: List[Farm] = []
    for sample in SAMPLE_FARMS:
        farm = Farm(
            id=f"farm_{uuid.uuid4().hex[:12]}",
            user_id=user.id,
            name=sample["name"],
            name_bn=sample["name_bn"],
            crop=sample["crop"],
            district_id=sample["district_id"],
            lat=sample["lat"],
            lng=sample["lng"],
            area_acres=sample["area_acres"],
            planting_date=sample["planting_date"],
            sample=False,
        )
        db.add(farm)
        farms.append(farm)
    db.flush()

    for farm in farms:
        db.add(CropCycle(
            farm_id=farm.id,
            season="aman" if farm.crop == "rice" else "rabi",
            crop=farm.crop,
            start_date=farm.planting_date,
            status="active",
        ))
        # Dated before the demo checks, so the feed leads with the most recent things.
        record_activity(
            db,
            user_id=user.id,
            farm_id=farm.id,
            kind="farm",
            text_en=f"Added field “{farm.name}”",
            text_bn=f"নতুন জমি যোগ হয়েছে: “{farm.name_bn or farm.name}”",
            created_at=_naive_utc(now) - timedelta(days=14),
        )

    today = _naive_utc(now).date()
    for days_ago, title_en, title_bn in _NOTES:
        db.add(FieldObservation(
            farm_id=farms[0].id,
            user_id=user.id,
            date=(today - timedelta(days=days_ago)).isoformat(),
            kind="note",
            title_en=title_en,
            title_bn=title_bn,
        ))

    _seed_scans(db, user, farms, now)
    db.commit()
    db.refresh(user)
    return user

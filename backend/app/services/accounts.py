"""Removing an account, and everything that belongs to it."""
import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import settings
from app.models.crop_scan import CropScan
from app.models.user import User

logger = logging.getLogger(__name__)


def delete_user_and_files(db: Session, user: User) -> None:
    """Permanently remove the user, their fields, notes and scans, and the photos they uploaded."""
    image_paths = [
        row[0] for row in db.query(CropScan.image_path).filter(CropScan.user_id == user.id).all()
    ]
    db.delete(user)
    db.commit()

    for stored in image_paths:
        if not stored:
            continue
        try:
            # Older rows stored "uploads/<name>"; only the file name is ever trusted.
            (settings.UPLOAD_DIR / Path(stored).name).unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not remove uploaded image %s", stored)

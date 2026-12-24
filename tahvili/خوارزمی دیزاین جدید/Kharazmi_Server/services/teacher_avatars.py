"""Private teacher photos, bounded decoding, and atomic pointer replacement."""
import io
import logging
import re
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import update

from models import Teacher
from storage import resolve_existing, storage_dir, storage_path

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
_ALLOWED = frozenset({"JPEG", "PNG", "WEBP"})
_NEW_FILENAME = re.compile(r"[0-9a-f]{32}\.jpg")
_LEGACY_FILENAME = re.compile(r"[\w-]{1,120}\.(?:jpe?g|png|webp)", re.IGNORECASE | re.ASCII)
_PREFIX = "private-avatar:"
log = logging.getLogger(__name__)


def _private_path(reference: str | None) -> Path | None:
    if not reference or not reference.startswith(_PREFIX):
        return None
    name = reference.removeprefix(_PREFIX)
    return Path(storage_path("teacher_avatars", name)) if _NEW_FILENAME.fullmatch(name) else None


def avatar_path(reference: str | None) -> Path | None:
    path = _private_path(reference)
    if path is None and reference and _LEGACY_FILENAME.fullmatch(reference):
        legacy = resolve_existing("profiles", reference)
        path = Path(legacy) if legacy else None
    return path if path is not None and path.is_file() else None


def normalize_avatar(contents: bytes) -> bytes:
    if not 1 <= len(contents) <= MAX_UPLOAD_BYTES:
        raise HTTPException(400, "حجم تصویر نباید بیش از ۵ مگابایت باشد")
    try:
        with Image.open(io.BytesIO(contents), formats=sorted(_ALLOWED)) as src:
            if src.width * src.height > 16_000_000 or getattr(src, "is_animated", False):
                raise ValueError("unsupported dimensions or animation")
            corrected = ImageOps.exif_transpose(src)
            corrected.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
            # A fresh canvas does not copy EXIF, location, ICC or other source metadata.
            rgba = corrected.convert("RGBA")
            clean = Image.new("RGB", rgba.size, "white")
            clean.paste(rgba, mask=rgba.getchannel("A"))
            output = io.BytesIO()
            clean.save(output, format="JPEG", quality=88)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, SyntaxError) as exc:
        raise HTTPException(400, "تصویر معتبر JPG، PNG یا WebP ثابت انتخاب کنید") from exc


def _remove(path: Path | None) -> None:
    if path is not None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            log.warning("Unable to clean up an unreferenced teacher avatar")


def replace_avatar(db, teacher: Teacher, contents: bytes) -> None:
    packed = normalize_avatar(contents)
    previous = teacher.profile_image
    filename = f"{uuid4().hex}.jpg"
    path = Path(storage_dir("teacher_avatars")) / filename
    with path.open("xb") as out:
        try:
            out.write(packed)
            out.flush()
        except OSError:
            out.close()
            _remove(path)
            raise
    try:
        changed = db.execute(update(Teacher).where(
            Teacher.id == teacher.id, Teacher.is_deleted.is_(False), Teacher.is_suspended.is_(False),
            Teacher.is_approved.is_(True), Teacher.profile_image == previous,
        ).values(profile_image=_PREFIX + filename))
        if changed.rowcount != 1:
            raise HTTPException(409, "عکس در این فاصله تغییر کرده است؛ دوباره تلاش کنید")
        db.commit()
    except Exception:
        db.rollback()
        _remove(path)
        raise
    # Only delete unshared files created by this flow and only after commit.
    _remove(_private_path(previous))

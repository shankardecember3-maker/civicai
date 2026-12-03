"""Checks and saves uploaded photos/videos safely."""
import io
import uuid
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from config import (IMAGE_EXTENSIONS, MAX_IMAGE_MB, MAX_VIDEO_MB,
                    UPLOAD_DIR, VIDEO_EXTENSIONS)


def save_upload(uploaded_file):
    """Validate and save one Streamlit uploaded file.
    Returns (relative_path, 'image'|'video', None) on success,
    or (None, None, error_message) on failure."""
    name = uploaded_file.name
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    data = uploaded_file.getvalue()
    size_mb = len(data) / (1024 * 1024)

    UPLOAD_DIR.mkdir(exist_ok=True)

    if ext in IMAGE_EXTENSIONS:
        if size_mb > MAX_IMAGE_MB:
            return None, None, f"{name}: image is larger than {MAX_IMAGE_MB} MB."
        try:
            img = Image.open(io.BytesIO(data))
            img.verify()                      # is it really an image?
            img = Image.open(io.BytesIO(data))  # verify() closes the file, so reopen
            img = img.convert("RGB")          # also removes hidden metadata such as GPS
            img.thumbnail((1280, 1280))       # shrink big phone photos
        except (UnidentifiedImageError, OSError):
            return None, None, f"{name}: this is not a valid image."
        filename = f"{uuid.uuid4().hex}.jpg"
        img.save(UPLOAD_DIR / filename, "JPEG", quality=85)
        return filename, "image", None

    if ext in VIDEO_EXTENSIONS:
        if size_mb > MAX_VIDEO_MB:
            return None, None, f"{name}: video is larger than {MAX_VIDEO_MB} MB."
        filename = f"{uuid.uuid4().hex}.{ext}"
        (UPLOAD_DIR / filename).write_bytes(data)
        return filename, "video", None

    allowed = ", ".join(sorted(IMAGE_EXTENSIONS | VIDEO_EXTENSIONS))
    return None, None, f"{name}: file type not allowed (use {allowed})."


def full_path(filename: str) -> Path:
    # Path(...).name strips any folder parts, so a bad value cannot escape uploads/
    return UPLOAD_DIR / Path(filename).name

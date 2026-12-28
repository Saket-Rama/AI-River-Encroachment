"""Secure satellite image upload validation and persistence."""

from __future__ import annotations

import uuid
from pathlib import Path

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from utils.preprocessing import validate_image_file


def save_validated_upload(file_storage: FileStorage) -> Path:
    """Validate uploaded satellite file extension + magic header and save safely."""
    if not file_storage or not file_storage.filename:
        raise ValueError("No satellite image file was provided.")

    safe_name = secure_filename(file_storage.filename)
    if "." not in safe_name:
        raise ValueError("Uploaded file must include a valid image extension (.tif, .tiff, .png, .jpg).")

    ext = safe_name.rsplit(".", 1)[1].lower()
    allowed = set(current_app.config["ALLOWED_EXTENSIONS"])
    if ext not in allowed:
        raise ValueError(f"Unsupported image format '.{ext}'. Allowed: {', '.join(sorted(allowed))}.")

    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    upload_dir.mkdir(parents=True, exist_ok=True)

    unique_name = f"{uuid.uuid4().hex}_{safe_name}"
    dest_path = upload_dir / unique_name
    file_storage.save(str(dest_path))

    try:
        validate_image_file(dest_path, allowed)
    except Exception:
        dest_path.unlink(missing_ok=True)
        raise

    return dest_path

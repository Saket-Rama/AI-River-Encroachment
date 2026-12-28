"""Application configuration for RiverWatch AI."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """Base Flask and pipeline configuration."""

    APP_NAME = "RiverWatch AI"
    SECRET_KEY = os.environ.get("FLASK_SECRET_KEY") or os.urandom(32).hex()

    # Session and Security Settings
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    SESSION_LIFETIME_MINUTES = int(os.environ.get("SESSION_LIFETIME_MINUTES", "60"))
    REMEMBER_ME_DAYS = int(os.environ.get("REMEMBER_ME_DAYS", "7"))
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=SESSION_LIFETIME_MINUTES)
    WTF_CSRF_TIME_LIMIT = 3600

    # Rate Limiting
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")

    # Upload & Storage Directories
    UPLOAD_FOLDER = str(BASE_DIR / "uploads")
    OUTPUT_FOLDER = str(BASE_DIR / "outputs")
    DATA_FOLDER = str(BASE_DIR / "data")
    MODEL_PATH = os.environ.get("UNET_MODEL_PATH", str(BASE_DIR / "models" / "unet_model.keras"))
    MAX_CONTENT_LENGTH = int(os.environ.get("MAX_UPLOAD_MB", "50")) * 1024 * 1024
    ALLOWED_EXTENSIONS = {"tif", "tiff", "png", "jpg", "jpeg"}

    # MySQL Configuration
    MYSQL_HOST = os.environ.get("MYSQL_HOST", "127.0.0.1")
    MYSQL_PORT = int(os.environ.get("MYSQL_PORT", "3306"))
    MYSQL_USER = os.environ.get("MYSQL_USER", "riverwatch")
    MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "")
    MYSQL_DB = os.environ.get("MYSQL_DB", "riverwatch_ai")

    # Segmentation & GIS Defaults
    UNET_TILE_SIZE = int(os.environ.get("UNET_TILE_SIZE", "256"))
    DEFAULT_PROTECTION_BUFFER_METERS = float(os.environ.get("DEFAULT_PROTECTION_BUFFER_METERS", "30.0"))
    DEFAULT_REGULATED_BUFFER_METERS = float(os.environ.get("DEFAULT_REGULATED_BUFFER_METERS", "100.0"))


class TestingConfig(Config):
    """Isolated testing configuration."""

    TESTING = True
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False

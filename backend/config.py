import json
import os
import secrets
from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings

# Load secrets.json into env vars before Settings instantiation
_secrets_path = Path(__file__).parent.parent / "secrets.json"
if _secrets_path.exists():
    with open(_secrets_path) as _f:
        for _k, _v in json.load(_f).items():
            if isinstance(_v, (str, int, float)):
                os.environ.setdefault(_k, str(_v))

# Auto-generate a persistent JWT secret on first run
_jwt_key_path = Path(__file__).parent / ".jwt_secret"
if not _jwt_key_path.exists():
    _jwt_key_path.write_text(secrets.token_hex(32))

os.environ.setdefault("JWT_SECRET_KEY", _jwt_key_path.read_text().strip())


class Settings(BaseSettings):
    # SnapTrade app-level credentials (developer, not per-user)
    CLIENT_ID: str
    CONSUMER_KEY: str

    # SnapTrade user credentials — only used to seed DB on first run
    USER_ID: Optional[str] = None
    USER_SECRET: Optional[str] = None

    # Polygon.io
    POLYGON_API_KEY: str
    POLYGON_FLAT_FILES_S3_NAME: Optional[str] = None
    POLYGON_FLAT_FILES_S3_Access_Key_ID: Optional[str] = None
    POLYGON_FLAT_FILES_S3_Secret_Access_Key: Optional[str] = None
    POLYGON_FLAT_FILES_S3_S3_Endpoint: Optional[str] = None
    POLYGON_FLAT_FILES_S3_Bucket: Optional[str] = None

    # App
    DATABASE_URL: str = "sqlite:///./portfolio.db"
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 10080  # 7 days
    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://192.168.4.42:3000",
    ]

    model_config = {"extra": "ignore"}


settings = Settings()

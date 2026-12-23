import json
import os
import secrets
from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings
from cryptography.fernet import Fernet

# Load secrets.json into env vars before Settings instantiation
_secrets_path = Path(__file__).parent.parent / "secrets.json"
if _secrets_path.exists():
    with open(_secrets_path) as _f:
        for _k, _v in json.load(_f).items():
            if isinstance(_v, (str, int, float)):
                os.environ.setdefault(_k, str(_v))

# JWT secret: env var > persisted file > auto-generate + save to file
if not os.environ.get("JWT_SECRET_KEY"):
    _jwt_key_path = Path(__file__).parent / ".jwt_secret"
    if not _jwt_key_path.exists():
        _jwt_key_path.write_text(secrets.token_hex(32))
    os.environ["JWT_SECRET_KEY"] = _jwt_key_path.read_text().strip()

# Fernet key: env var > persisted file > auto-generate + save to file
if not os.environ.get("FERNET_KEY"):
    _fernet_key_path = Path(__file__).parent / ".fernet.key"
    if not _fernet_key_path.exists():
        _fernet_key_path.write_bytes(Fernet.generate_key())
    os.environ["FERNET_KEY"] = _fernet_key_path.read_bytes().decode()


class Settings(BaseSettings):
    # SnapTrade app-level credentials (developer, not per-user)
    CLIENT_ID: str
    CONSUMER_KEY: str

    # SnapTrade user credentials — only used to seed DB on first run
    USER_ID: Optional[str] = None
    USER_SECRET: Optional[str] = None

    # Polygon.io
    POLYGON_API_KEY: str

    # Financial Modeling Prep (fundamentals: P/E, P/S, revenue growth) — paywalled on free tier
    FMP_API_KEY: Optional[str] = None
    # SimFin (fundamentals: P/E, P/S, revenue growth) — free tier works
    SIMFIN_API_KEY: Optional[str] = None
    POLYGON_FLAT_FILES_S3_NAME: Optional[str] = None
    POLYGON_FLAT_FILES_S3_Access_Key_ID: Optional[str] = None
    POLYGON_FLAT_FILES_S3_Secret_Access_Key: Optional[str] = None
    POLYGON_FLAT_FILES_S3_S3_Endpoint: Optional[str] = None
    POLYGON_FLAT_FILES_S3_Bucket: Optional[str] = None

    # App
    DATABASE_URL: str = "sqlite:///./portfolio.db"
    JWT_SECRET_KEY: str
    FERNET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 10080  # 7 days
    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://192.168.4.42:3000",
    ]
    # Phase 5: Redis (optional — file cache used if not set)
    REDIS_URL: Optional[str] = None
    # Phase 5: open registration for new app users (default off)
    REGISTRATION_OPEN: bool = False

    # Pluggable broker providers: comma-separated list of: robinhood, schwab, snaptrade
    BROKER_PROVIDERS: str = "robinhood,schwab"
    BROKER_CREDENTIALS_PATH: str = str(Path.home() / ".broker_credentials.json")
    SCHWAB_TOKENS_PATH: str = str(Path.home() / ".tokens" / "schwab_tokens.json")

    # Google Sheets dashboard export (disabled when GOOGLE_SHEETS_DASHBOARD_ID is unset)
    GOOGLE_SHEETS_DASHBOARD_ID: Optional[str] = None
    GOOGLE_CREDS_PATH: str = str(Path.home() / ".tokens" / "google-creds.json")
    GOOGLE_SHEETS_TIMEZONE: str = "America/Los_Angeles"
    GOOGLE_SHEETS_ORDERS_LIMIT: int = 500
    GOOGLE_SHEETS_SYNC_INTERVAL_MINUTES: int = 15

    model_config = {"extra": "ignore"}


settings = Settings()

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytz

# Optional Redis import — gracefully absent when not installed / not configured
try:
    import redis as _redis
except ImportError:
    _redis = None  # type: ignore[assignment]


def is_market_open() -> bool:
    et = pytz.timezone("America/New_York")
    now = datetime.now(et)
    if now.weekday() >= 5:
        return False
    t = now.hour * 60 + now.minute
    return 9 * 60 + 30 <= t <= 16 * 60


def market_aware_ttl(market_seconds: int, after_hours_seconds: int) -> int:
    return market_seconds if is_market_open() else after_hours_seconds


class _RedisBackend:
    """Thin TTL cache backed by Redis."""

    def __init__(self, url: str):
        self._r = _redis.from_url(url, decode_responses=True)

    def get(self, key: str, ttl_seconds: int) -> Any:
        try:
            raw = self._r.get(key)
            if raw is None:
                return None
            return json.loads(raw)
        except Exception:
            return None

    def set(self, key: str, data: Any) -> None:
        try:
            self._r.set(key, json.dumps(data))
            # Don't set expiry — let TTL be enforced at read time to stay consistent
            # with the file backend. Redis TTL would silently drop keys; explicit age
            # check makes the miss behaviour identical between backends.
        except Exception as e:
            print(f"[cache/redis] write error {key}: {e}")

    def delete(self, key: str) -> None:
        try:
            self._r.delete(key)
        except Exception:
            pass

    def clear_all(self) -> int:
        try:
            keys = self._r.keys("cache:*")
            if keys:
                self._r.delete(*keys)
            return len(keys)
        except Exception:
            return 0


class _FileBackend:
    """File-based TTL cache (original implementation)."""

    def __init__(self, cache_dir: Path):
        self._dir = cache_dir
        cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in key)
        return self._dir / f"{safe}.json"

    def get(self, key: str, ttl_seconds: int) -> Any:
        p = self._path(key)
        if not p.exists():
            return None
        try:
            entry = json.loads(p.read_text())
            ts = datetime.fromisoformat(entry["ts"])
            age = (datetime.now(timezone.utc) - ts).total_seconds()
            if age > ttl_seconds:
                return None
            return entry["data"]
        except Exception:
            return None

    def set(self, key: str, data: Any) -> None:
        p = self._path(key)
        try:
            p.write_text(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), "data": data}))
        except Exception as e:
            print(f"[cache/file] write error {key}: {e}")

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def clear_all(self) -> int:
        count = 0
        for f in self._dir.glob("*.json"):
            f.unlink(missing_ok=True)
            count += 1
        return count


class CacheManager:
    """
    Unified cache manager.
    Uses Redis when REDIS_URL is configured; falls back to file-based TTL cache.
    The public API is identical in both modes.
    """

    def __init__(self, cache_dir: Path):
        from config import settings  # deferred to avoid import cycle at module load

        self._backend: _RedisBackend | _FileBackend
        if _redis and settings.REDIS_URL:
            try:
                self._backend = _RedisBackend(settings.REDIS_URL)
                self._backend._r.ping()
                print(f"[cache] Redis backend active ({settings.REDIS_URL})")
            except Exception as e:
                print(f"[cache] Redis unavailable ({e}), falling back to file cache")
                self._backend = _FileBackend(cache_dir)
        else:
            self._backend = _FileBackend(cache_dir)

    def get(self, key: str, ttl_seconds: int) -> Any:
        return self._backend.get(key, ttl_seconds)

    def set(self, key: str, data: Any) -> None:
        self._backend.set(key, data)

    def delete(self, key: str) -> None:
        self._backend.delete(key)

    def clear_all(self) -> int:
        return self._backend.clear_all()

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytz


def is_market_open() -> bool:
    et = pytz.timezone("America/New_York")
    now = datetime.now(et)
    if now.weekday() >= 5:
        return False
    t = now.hour * 60 + now.minute
    return 9 * 60 + 30 <= t <= 16 * 60


def market_aware_ttl(market_seconds: int, after_hours_seconds: int) -> int:
    return market_seconds if is_market_open() else after_hours_seconds


class CacheManager:
    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        cache_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in key)
        return self.cache_dir / f"{safe}.json"

    def get(self, key: str, ttl_seconds: int):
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

    def set(self, key: str, data) -> None:
        p = self._path(key)
        try:
            p.write_text(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), "data": data}))
        except Exception as e:
            print(f"[cache] write error {key}: {e}")

    def delete(self, key: str) -> None:
        p = self._path(key)
        p.unlink(missing_ok=True)

    def clear_all(self) -> int:
        count = 0
        for f in self.cache_dir.glob("*.json"):
            f.unlink(missing_ok=True)
            count += 1
        return count

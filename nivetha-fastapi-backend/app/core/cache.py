import threading
import time
from typing import Any, Optional

_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_LOCK = threading.Lock()


def get_cache(key: str) -> Optional[Any]:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        if not entry:
            return None

        expires_at, value = entry
        if now > expires_at:
            _CACHE.pop(key, None)
            return None

        return value


def set_cache(key: str, value: Any, ttl_seconds: int = 120) -> None:
    if not key or ttl_seconds <= 0:
        return

    expires_at = time.monotonic() + ttl_seconds
    with _CACHE_LOCK:
        _CACHE[key] = (expires_at, value)


def clear_cache(prefix: Optional[str] = None) -> None:
    with _CACHE_LOCK:
        if prefix is None:
            _CACHE.clear()
            return

        matching_keys = [k for k in _CACHE if k.startswith(prefix)]
        for key in matching_keys:
            _CACHE.pop(key, None)
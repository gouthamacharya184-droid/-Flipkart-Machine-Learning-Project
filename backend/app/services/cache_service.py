"""Thread-safe LRU + persistent disk caching for DataFrames and precomputed analytics payloads."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Tuple

import pandas as pd

from app.config import settings


logger = logging.getLogger("flipkart_csat.cache")

_LOCK = threading.RLock()
_DF_CACHE: OrderedDict[Tuple[str, str, int], pd.DataFrame] = OrderedDict()
_RESP_CACHE: OrderedDict[str, Any] = OrderedDict()
_MAX_DF_ITEMS = 4
_MAX_RESP_ITEMS = 64


def _disk_cache_dir() -> Path:
    env_cache = os.environ.get("CACHE_DIR", "").strip()
    d = Path(env_cache) if env_cache else (settings.storage_root / "cache")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _disk_cache_path(dataset_id: str, namespace: str) -> Path:
    safe_id = "".join(c for c in dataset_id if c.isalnum() or c in ("-", "_"))
    safe_ns = "".join(c for c in namespace if c.isalnum() or c in ("-", "_"))
    return _disk_cache_dir() / f"{safe_id}_{safe_ns}.json"


def _meta_fingerprint(updated_at: Any, role_map: dict[str, str], checksum: str | None = None) -> str:
    raw = json.dumps({"updated_at": str(updated_at), "role_map": role_map, "checksum": checksum or ""}, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def get_persistent_cache(
    dataset_id: str,
    namespace: str,
    updated_at: Any,
    role_map: dict[str, str],
    checksum: str | None = None,
) -> tuple[Any | None, str | None, str | None]:
    """Read precomputed analytics from memory or persistent disk cache.
    Returns (payload, source['memory'|'disk'|None], cached_at_iso).
    """
    fp = _meta_fingerprint(updated_at, role_map, checksum)
    mem_key = f"persist:{dataset_id}:{namespace}:{fp}"
    with _LOCK:
        if mem_key in _RESP_CACHE:
            _RESP_CACHE.move_to_end(mem_key)
            entry = _RESP_CACHE[mem_key]
            return entry["payload"], "memory", entry["cached_at"]

    path = _disk_cache_path(dataset_id, namespace)
    if not path.exists():
        return None, None, None
    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
        if envelope.get("fingerprint") != fp:
            return None, None, None
        payload = envelope.get("payload")
        cached_at = envelope.get("cached_at")
        if payload is None:
            return None, None, None
        with _LOCK:
            _RESP_CACHE[mem_key] = {"payload": payload, "cached_at": cached_at}
            _RESP_CACHE.move_to_end(mem_key)
            while len(_RESP_CACHE) > _MAX_RESP_ITEMS:
                _RESP_CACHE.popitem(last=False)
        return payload, "disk", cached_at
    except Exception as exc:
        logger.warning("Failed to read persistent cache %s: %s", path, exc)
        return None, None, None


def set_persistent_cache(
    dataset_id: str,
    namespace: str,
    updated_at: Any,
    role_map: dict[str, str],
    payload: Any,
    checksum: str | None = None,
) -> str:
    """Atomically write precomputed analytics payload to memory and persistent disk cache."""
    fp = _meta_fingerprint(updated_at, role_map, checksum)
    cached_at = datetime.now(timezone.utc).isoformat()
    mem_key = f"persist:{dataset_id}:{namespace}:{fp}"
    with _LOCK:
        _RESP_CACHE[mem_key] = {"payload": payload, "cached_at": cached_at}
        _RESP_CACHE.move_to_end(mem_key)
        while len(_RESP_CACHE) > _MAX_RESP_ITEMS:
            _RESP_CACHE.popitem(last=False)

    path = _disk_cache_path(dataset_id, namespace)
    tmp_path = path.with_suffix(".json.tmp")
    try:
        envelope = {
            "dataset_id": dataset_id,
            "namespace": namespace,
            "fingerprint": fp,
            "cached_at": cached_at,
            "payload": payload,
        }
        tmp_path.write_text(json.dumps(envelope), encoding="utf-8")
        os.replace(str(tmp_path), str(path))
    except Exception as exc:
        logger.warning("Failed to write persistent cache %s: %s", path, exc)
        tmp_path.unlink(missing_ok=True)
    return cached_at


def get_cached_dataframe(
    dataset_id: str,
    version: str,
    file_path: Path,
    loader: Callable[[], pd.DataFrame],
) -> pd.DataFrame:
    """Return cached DataFrame keyed by (dataset_id, version, file_mtime_ns)."""
    try:
        mtime_ns = file_path.stat().st_mtime_ns
    except OSError:
        mtime_ns = 0
    key = (dataset_id, version, mtime_ns)
    with _LOCK:
        if key in _DF_CACHE:
            _DF_CACHE.move_to_end(key)
            return _DF_CACHE[key]

    df = loader()
    with _LOCK:
        # Evict stale versions for the same (dataset_id, version)
        stale_keys = [k for k in _DF_CACHE if k[0] == dataset_id and k[1] == version and k[2] != mtime_ns]
        for sk in stale_keys:
            _DF_CACHE.pop(sk, None)
        _DF_CACHE[key] = df
        _DF_CACHE.move_to_end(key)
        while len(_DF_CACHE) > _MAX_DF_ITEMS:
            _DF_CACHE.popitem(last=False)
    return df


def make_cache_key(prefix: str, **parts: Any) -> str:
    raw = json.dumps(parts, sort_keys=True, default=str)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"{prefix}:{digest}"


def get_cached_response(key: str) -> Any | None:
    with _LOCK:
        if key in _RESP_CACHE:
            _RESP_CACHE.move_to_end(key)
            return _RESP_CACHE[key]
    return None


def set_cached_response(key: str, value: Any) -> None:
    with _LOCK:
        _RESP_CACHE[key] = value
        _RESP_CACHE.move_to_end(key)
        while len(_RESP_CACHE) > _MAX_RESP_ITEMS:
            _RESP_CACHE.popitem(last=False)


def invalidate_dataset_cache(dataset_id: str) -> None:
    """Clear all cached DataFrames, memory responses, and persistent disk caches for dataset_id."""
    with _LOCK:
        df_keys = [k for k in _DF_CACHE if k[0] == dataset_id]
        for k in df_keys:
            _DF_CACHE.pop(k, None)
        resp_keys = [k for k in _RESP_CACHE if dataset_id in k]
        for k in resp_keys:
            _RESP_CACHE.pop(k, None)
    try:
        safe_id = "".join(c for c in dataset_id if c.isalnum() or c in ("-", "_"))
        for f in _disk_cache_dir().glob(f"{safe_id}_*.json"):
            f.unlink(missing_ok=True)
    except Exception as exc:
        logger.warning("Failed to clear disk cache for dataset '%s': %s", dataset_id, exc)

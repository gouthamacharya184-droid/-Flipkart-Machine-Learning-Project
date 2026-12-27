"""Thread-safe LRU caching for loaded DataFrames and computed analytics payloads."""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Tuple

import pandas as pd


_LOCK = threading.RLock()
_DF_CACHE: OrderedDict[Tuple[str, str, int], pd.DataFrame] = OrderedDict()
_RESP_CACHE: OrderedDict[str, Any] = OrderedDict()
_MAX_DF_ITEMS = 4
_MAX_RESP_ITEMS = 64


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
    """Clear all cached DataFrames and computed analytics belonging to dataset_id."""
    with _LOCK:
        df_keys = [k for k in _DF_CACHE if k[0] == dataset_id]
        for k in df_keys:
            _DF_CACHE.pop(k, None)
        resp_keys = [k for k in _RESP_CACHE if dataset_id in k]
        for k in resp_keys:
            _RESP_CACHE.pop(k, None)

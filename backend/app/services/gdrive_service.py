"""Google Drive CSV streaming download, validation, persistent caching, and idempotent startup sync."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import unquote

import httpx
from sqlalchemy.orm import Session

from app import database
from app.config import settings
from app.models import ColumnMapping, Dataset
from app.services.analytics_service import compute_overview_dashboard
from app.services.cache_service import (
    get_persistent_cache,
    invalidate_dataset_cache,
    make_cache_key,
    set_cached_response,
    set_persistent_cache,
)
from app.services.cleaning_service import reset_cleaning_steps
from app.services.csv_profiler import (
    detect_encoding_and_delimiter,
    load_csv_from_path,
    profile_dataframe,
    suggest_semantic_mappings,
)
from app.services.filtering import get_dataset_and_df
from app.utils.security import safe_resolve_path, sanitize_filename
from app.utils.stats_helpers import clean_json


logger = logging.getLogger("flipkart_csat.gdrive")

_INIT_LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()
_INIT_THREAD: Optional[threading.Thread] = None
_CHECKED_THIS_BOOT = False

_ACTION_RE = re.compile(r'action="([^"]+)"', re.IGNORECASE)
_INPUT_RE = re.compile(r'<input[^>]+name="([^"]+)"[^>]+value="([^"]*)"', re.IGNORECASE)
_DISP_FILENAME_RE = re.compile(r'filename\*?=(?:UTF-8\'\')?"?([^";\r\n]+)"?', re.IGNORECASE)

_STAGE_ORDER = [
    "initializing_analytics",
    "connecting_drive",
    "downloading_dataset",
    "validating_csv",
    "profiling_columns",
    "preparing_analytics",
    "loading_visualizations",
    "dashboard_ready",
]

_STATE: Dict[str, Any] = {
    "status": "idle",  # idle | initializing | ready | degraded | error
    "stage": "initializing_analytics",
    "stage_index": 0,
    "stages": _STAGE_ORDER,
    "message": "Waiting to initialize default dataset.",
    "dataset_id": None,
    "source_type": "google_drive",
    "file_id": settings.GOOGLE_DRIVE_FILE_ID,
    "source_url": f"https://drive.google.com/uc?export=download&id={settings.GOOGLE_DRIVE_FILE_ID}",
    "filename": None,
    "row_count": None,
    "col_count": None,
    "checksum_sha256": None,
    "cache_status": "none",
    "stale": False,
    "error": None,
    "last_synced_at": None,
}


class GoogleDriveDownloadError(RuntimeError):
    """Explicit failure while downloading or validating Google Drive CSV."""


def _set_state(**kwargs: Any) -> None:
    with _STATE_LOCK:
        _STATE.update(kwargs)
        stage = _STATE.get("stage")
        if stage in _STAGE_ORDER:
            _STATE["stage_index"] = _STAGE_ORDER.index(stage)


def _dataset_file_exists(ds: Optional[Dataset]) -> bool:
    return bool(ds and ds.original_path and Path(ds.original_path).exists())


def resolve_active_dataset(db: Session) -> Optional[Dataset]:
    """Single authoritative DB lookup for the active valid dataset.

    Priority:
    1. Dataset marked is_default=True whose stored CSV exists on disk.
    2. Dataset matching configured GOOGLE_DRIVE_FILE_ID whose stored CSV exists on disk.
    3. Most recently updated ready dataset whose stored CSV exists on disk.
    """
    candidates = (
        db.query(Dataset)
        .filter(Dataset.status == "ready")
        .order_by(Dataset.is_default.desc(), Dataset.updated_at.desc())
        .all()
    )
    for ds in candidates:
        if ds.is_default and _dataset_file_exists(ds):
            return ds
    for ds in candidates:
        if ds.source_file_id == settings.GOOGLE_DRIVE_FILE_ID and _dataset_file_exists(ds):
            return ds
    for ds in candidates:
        if _dataset_file_exists(ds):
            return ds
    return None


def get_default_dataset_status_snapshot() -> Dict[str, Any]:
    """Thread-safe snapshot of current initialization / cache state, verified against live DB."""
    with _STATE_LOCK:
        snap = dict(_STATE)

    db = database.SessionLocal()
    try:
        # Validate in-memory dataset_id against live DB & disk so deleted/stale UUIDs are never returned
        snap_id = snap.get("dataset_id")
        valid_snap_ds = None
        if snap_id:
            candidate = db.query(Dataset).filter(Dataset.id == snap_id).first()
            if _dataset_file_exists(candidate):
                valid_snap_ds = candidate
            else:
                logger.warning("Clearing stale in-memory dataset_id '%s' (missing in DB or on disk).", snap_id)
                snap["dataset_id"] = None
                if snap.get("status") in ("ready", "degraded"):
                    snap["status"] = "idle"
                    snap["stage"] = "initializing_analytics"
                    snap["stage_index"] = 0
                    snap["message"] = "Previous dataset reference is no longer available; re-resolving active dataset."
                with _STATE_LOCK:
                    _STATE["dataset_id"] = None
                    if _STATE.get("status") in ("ready", "degraded"):
                        _STATE["status"] = "idle"
                        _STATE["stage"] = "initializing_analytics"
                        _STATE["stage_index"] = 0

        ds = _find_default_dataset(db)
        if ds and _dataset_file_exists(ds):
            snap["dataset_id"] = ds.id
            snap["filename"] = ds.original_filename
            snap["row_count"] = ds.row_count
            snap["col_count"] = ds.col_count
            snap["checksum_sha256"] = ds.checksum_sha256
            if not snap.get("last_synced_at") and ds.last_synced_at:
                snap["last_synced_at"] = ds.last_synced_at.isoformat()
            if snap.get("cache_status") in ("none", None):
                snap["cache_status"] = ds.cache_status
            if snap.get("status") == "idle":
                snap["status"] = "ready" if ds.cache_status != "stale_fallback" else "degraded"
                snap["stage"] = "dashboard_ready"
                snap["stage_index"] = _STAGE_ORDER.index("dashboard_ready")
                snap["message"] = "Dashboard ready (loaded from registered database record)."
        elif valid_snap_ds is None:
            active_ds = resolve_active_dataset(db)
            if active_ds:
                snap["dataset_id"] = active_ds.id
                snap["filename"] = active_ds.original_filename
                snap["row_count"] = active_ds.row_count
                snap["col_count"] = active_ds.col_count
                snap["checksum_sha256"] = active_ds.checksum_sha256
                snap["cache_status"] = active_ds.cache_status
    finally:
        db.close()
    return clean_json(snap)


def default_dataset_id(file_id: str | None = None) -> str:
    """Deterministic UUIDv5 for the configured Google Drive dataset across all serverless containers."""
    fid = (file_id or settings.GOOGLE_DRIVE_FILE_ID).strip()
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"flipkart-csat:gdrive:{fid}"))


def _find_default_dataset(db: Session) -> Optional[Dataset]:
    ds = db.query(Dataset).filter(Dataset.is_default.is_(True)).order_by(Dataset.updated_at.desc()).first()
    if ds:
        return ds
    return (
        db.query(Dataset)
        .filter(Dataset.source_file_id == settings.GOOGLE_DRIVE_FILE_ID)
        .order_by(Dataset.updated_at.desc())
        .first()
    )


def _is_html_payload(content_type: str, first_bytes: bytes) -> bool:
    ct = (content_type or "").lower()
    head = first_bytes[:2048].decode("utf-8", errors="ignore").lstrip().lower()
    if "text/html" in ct:
        return True
    html_markers = ("<!doctype html", "<html", "<head", "<title>google drive", "you need access", "sign in")
    return any(head.startswith(m) or (m in head[:800] and "<" in head[:200]) for m in html_markers)


def _extract_drive_confirm_url(html_text: str, file_id: str) -> Optional[str]:
    """Parse Google Drive large-file confirmation form when Drive returns an interstitial HTML warning."""
    lower = html_text.lower()
    if "confirm" not in lower and "download anyway" not in lower and "usercontent.google.com" not in lower:
        return None
    action_m = _ACTION_RE.search(html_text)
    if not action_m:
        return None
    action_url = action_m.group(1).replace("&amp;", "&")
    params = {}
    for name, val in _INPUT_RE.findall(html_text):
        params[name] = val
    if "id" not in params:
        params["id"] = file_id
    if "export" not in params:
        params["export"] = "download"
    qs = "&".join(f"{k}={v}" for k, v in params.items())
    sep = "&" if "?" in action_url else "?"
    return f"{action_url}{sep}{qs}"


def _classify_html_error(status_code: int, html_text: str) -> str:
    lower = html_text.lower()
    if status_code in (401, 403) or "you need access" in lower or "request access" in lower or "sign in" in lower:
        return "Google Drive permission denied or sign-in required for this file."
    if status_code == 404 or "does not exist" in lower or "not found" in lower:
        return "Google Drive file was deleted or not found (404)."
    return "Google Drive returned an HTML webpage instead of a CSV dataset."


def download_google_drive_csv_to_temp(
    file_id: str,
    timeout_seconds: int,
    max_size_mb: int,
    retry_count: int,
) -> Tuple[Path, str, str, int]:
    """Stream-download CSV from Google Drive into a validated temporary file.
    Returns (temp_path, resolved_filename, sha256_hex, size_bytes).
    """
    direct_url = f"https://drive.google.com/uc?export=download&id={file_id}"
    max_bytes = max_size_mb * 1024 * 1024
    last_exc: Optional[Exception] = None

    for attempt in range(1, max(1, retry_count) + 1):
        temp_path = safe_resolve_path(settings.temp_dir, f"gdrive_{file_id}_{uuid.uuid4().hex[:8]}.csv.tmp")
        try:
            _set_state(
                stage="connecting_drive",
                message=f"Connecting to Google Drive (attempt {attempt}/{retry_count})...",
            )
            timeout = httpx.Timeout(float(timeout_seconds), connect=min(15.0, float(timeout_seconds)))
            with httpx.Client(follow_redirects=True, timeout=timeout) as client:
                url_to_fetch = direct_url
                for hop in range(2):
                    with client.stream("GET", url_to_fetch) as resp:
                        if resp.status_code in (401, 403):
                            raise GoogleDriveDownloadError("Google Drive permission denied (HTTP 403/401).")
                        if resp.status_code == 404:
                            raise GoogleDriveDownloadError("Google Drive file not found (HTTP 404).")
                        if resp.status_code >= 500:
                            raise httpx.HTTPStatusError(
                                f"Google Drive server error HTTP {resp.status_code}",
                                request=resp.request,
                                response=resp,
                            )
                        resp.raise_for_status()

                        ct = resp.headers.get("content-type", "")
                        disp = resp.headers.get("content-disposition", "")
                        filename = "Customer_support_data.csv"
                        if disp:
                            m = _DISP_FILENAME_RE.search(disp)
                            if m:
                                filename = sanitize_filename(unquote(m.group(1)))

                        _set_state(
                            stage="downloading_dataset",
                            message="Downloading dataset stream from Google Drive...",
                        )

                        chunks_iter = resp.iter_bytes(chunk_size=65536)
                        first_chunk = b""
                        for ch in chunks_iter:
                            if ch:
                                first_chunk = ch
                                break

                        if not first_chunk:
                            raise GoogleDriveDownloadError("Downloaded file from Google Drive is empty (0 bytes).")

                        if _is_html_payload(ct, first_chunk):
                            # Buffer small HTML interstitial (<= 512 KB) to inspect confirmation form or error
                            html_chunks = [first_chunk]
                            html_len = len(first_chunk)
                            for ch in chunks_iter:
                                html_chunks.append(ch)
                                html_len += len(ch)
                                if html_len > 524288:
                                    break
                            html_text = b"".join(html_chunks).decode("utf-8", errors="ignore")
                            if hop == 0:
                                confirm_url = _extract_drive_confirm_url(html_text, file_id)
                                if confirm_url:
                                    url_to_fetch = confirm_url
                                    continue
                            raise GoogleDriveDownloadError(_classify_html_error(resp.status_code, html_text))

                        hasher = hashlib.sha256()
                        total_bytes = 0
                        with open(temp_path, "wb") as fh:
                            fh.write(first_chunk)
                            hasher.update(first_chunk)
                            total_bytes += len(first_chunk)
                            if total_bytes > max_bytes:
                                raise GoogleDriveDownloadError(
                                    f"Google Drive file exceeds max allowed size ({max_size_mb} MB)."
                                )
                            for chunk in chunks_iter:
                                if not chunk:
                                    continue
                                total_bytes += len(chunk)
                                if total_bytes > max_bytes:
                                    raise GoogleDriveDownloadError(
                                        f"Google Drive file exceeds max allowed size ({max_size_mb} MB)."
                                    )
                                fh.write(chunk)
                                hasher.update(chunk)

                        if total_bytes <= 0:
                            raise GoogleDriveDownloadError("Downloaded dataset is empty (0 bytes).")

                        return temp_path, filename, hasher.hexdigest(), total_bytes

            raise GoogleDriveDownloadError("Unable to resolve Google Drive CSV stream.")

        except GoogleDriveDownloadError:
            temp_path.unlink(missing_ok=True)
            raise
        except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
            temp_path.unlink(missing_ok=True)
            last_exc = exc
            if attempt < retry_count:
                backoff = 1.5 * (2 ** (attempt - 1))
                logger.warning("Google Drive attempt %d failed (%s); retrying in %.1fs", attempt, exc, backoff)
                time.sleep(backoff)
        except Exception as exc:
            temp_path.unlink(missing_ok=True)
            raise GoogleDriveDownloadError(f"Unexpected error downloading Google Drive dataset: {exc}") from exc

    raise GoogleDriveDownloadError(f"Google Drive download failed after {retry_count} attempts: {last_exc}")


def _validate_and_profile_temp_csv(temp_path: Path) -> Tuple[str, str, Any, Dict[str, Any], list[Dict[str, Any]]]:
    """Validate encoding, delimiter, CSV parseability, and run profiling on temp file."""
    _set_state(stage="validating_csv", message="Validating downloaded CSV encoding, delimiter, and schema...")
    full_bytes = temp_path.read_bytes()
    encoding, delimiter = detect_encoding_and_delimiter(full_bytes)
    del full_bytes

    try:
        df = load_csv_from_path(temp_path, encoding=encoding, delimiter=delimiter)
    except Exception as exc:
        raise GoogleDriveDownloadError(f"Corrupted or unparseable CSV content: {exc}") from exc

    _set_state(stage="profiling_columns", message=f"Profiling {df.shape[0]:,} rows and {df.shape[1]} columns...")
    profile = profile_dataframe(df)
    suggested_mappings, target_candidates = suggest_semantic_mappings(df, profile["columns"])
    profile["target_candidates"] = target_candidates
    return encoding, delimiter, df, profile, suggested_mappings


def _get_role_map(db: Session, dataset_id: str) -> Dict[str, str]:
    mappings = db.query(ColumnMapping).filter(ColumnMapping.dataset_id == dataset_id).all()
    role_map: Dict[str, str] = {}
    for m in mappings:
        if m.semantic_role != "unmapped":
            if m.semantic_role not in role_map or m.confirmed:
                role_map[m.semantic_role] = m.column_name
    return role_map


def _prewarm_overview_cache(db: Session, dataset_id: str) -> None:
    _set_state(stage="preparing_analytics", message="Checking persistent analytics cache...")
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if ds is not None:
        role_map = _get_role_map(db, dataset_id)
        cached, _src, _ts = get_persistent_cache(
            dataset_id, "overview_original", ds.updated_at, role_map, ds.checksum_sha256
        )
        if cached is not None:
            _set_state(stage="loading_visualizations", message="Loaded precomputed analytics from cache.")
            cid = make_cache_key("overview", dataset_id=dataset_id, version="original", updated=ds.updated_at, roles=role_map)
            set_cached_response(cid, cached)
            return

    _set_state(stage="preparing_analytics", message="Preparing overview metrics and analytics...")
    dataset, df, role_map, col_profiles = get_dataset_and_df(db, dataset_id, "original")
    _set_state(stage="loading_visualizations", message="Loading interactive dashboard visualizations...")
    overview_payload = compute_overview_dashboard(df, role_map, col_profiles)
    set_persistent_cache(
        dataset_id, "overview_original", dataset.updated_at, role_map, overview_payload, dataset.checksum_sha256
    )
    cid = make_cache_key("overview", dataset_id=dataset_id, version="original", updated=dataset.updated_at, roles=role_map)
    set_cached_response(cid, overview_payload)


def sync_default_dataset(force_refresh: bool = False, make_active_default: bool = True) -> Dict[str, Any]:
    """Synchronize default Google Drive dataset synchronously (lock-protected & idempotent)."""
    global _CHECKED_THIS_BOOT

    with _INIT_LOCK:
        db = database.SessionLocal()
        temp_path: Optional[Path] = None
        try:
            file_id = settings.GOOGLE_DRIVE_FILE_ID.strip()
            source_url = f"https://drive.google.com/uc?export=download&id={file_id}"
            existing = _find_default_dataset(db)
            has_valid_cache = bool(
                existing and existing.original_path and Path(existing.original_path).exists()
            )

            _set_state(
                status="initializing",
                stage="initializing_analytics",
                message="Initializing analytics engine...",
                file_id=file_id,
                source_url=source_url,
                error=None,
                stale=False,
            )

            # Policy 1: Normal startup reuses any valid registered local cache WITHOUT hitting Google Drive.
            # Google Drive is only contacted on first import (no valid cache), explicit manual refresh,
            # or when DEFAULT_DATASET_REFRESH_POLICY == "always".
            should_use_cache_directly = (
                not force_refresh
                and has_valid_cache
                and settings.DEFAULT_DATASET_CACHE_ENABLED
                and settings.DEFAULT_DATASET_REFRESH_POLICY != "always"
            )
            if should_use_cache_directly and existing is not None:
                _CHECKED_THIS_BOOT = True
                if make_active_default and not existing.is_default:
                    existing.is_default = True
                    db.commit()
                _prewarm_overview_cache(db, existing.id)
                _set_state(
                    status="ready",
                    stage="dashboard_ready",
                    message="Dashboard ready (loaded from persistent cache).",
                    dataset_id=existing.id,
                    filename=existing.original_filename,
                    row_count=existing.row_count,
                    col_count=existing.col_count,
                    checksum_sha256=existing.checksum_sha256,
                    cache_status="cached",
                    stale=False,
                    error=None,
                    last_synced_at=existing.last_synced_at.isoformat() if existing.last_synced_at else None,
                )
                return get_default_dataset_status_snapshot()

            # Policy 2: Fetch from Google Drive with atomic replacement and stale-cache fallback
            try:
                temp_path, dl_filename, sha256_hex, size_bytes = download_google_drive_csv_to_temp(
                    file_id=file_id,
                    timeout_seconds=settings.GOOGLE_DRIVE_TIMEOUT_SECONDS,
                    max_size_mb=settings.DEFAULT_DATASET_MAX_SIZE_MB,
                    retry_count=settings.GOOGLE_DRIVE_RETRY_COUNT,
                )

                # If checksum matches existing valid cached default, skip re-profiling & preserve all ML models
                if has_valid_cache and existing is not None and existing.checksum_sha256 == sha256_hex:
                    temp_path.unlink(missing_ok=True)
                    temp_path = None
                    now_utc = datetime.now(timezone.utc)
                    existing.last_synced_at = now_utc
                    existing.last_sync_error = None
                    existing.cache_status = "cached"
                    existing.is_default = True
                    db.commit()
                    _CHECKED_THIS_BOOT = True
                    _prewarm_overview_cache(db, existing.id)
                    _set_state(
                        status="ready",
                        stage="dashboard_ready",
                        message="Dashboard ready (Google Drive source verified unchanged).",
                        dataset_id=existing.id,
                        filename=existing.original_filename,
                        row_count=existing.row_count,
                        col_count=existing.col_count,
                        checksum_sha256=existing.checksum_sha256,
                        cache_status="cached",
                        stale=False,
                        error=None,
                        last_synced_at=now_utc.isoformat(),
                    )
                    return get_default_dataset_status_snapshot()

                # Validate and profile the downloaded temp CSV BEFORE touching any existing dataset
                encoding, delimiter, df, profile, suggested_mappings = _validate_and_profile_temp_csv(temp_path)
                now_utc = datetime.now(timezone.utc)

                if existing is not None:
                    dataset_id = existing.id
                    target_path = safe_resolve_path(settings.originals_dir, f"{dataset_id}_{dl_filename}")
                    old_path = Path(existing.original_path) if existing.original_path else None
                    os.replace(str(temp_path), str(target_path))
                    temp_path = None
                    if old_path and old_path.exists() and old_path.resolve() != target_path.resolve():
                        old_path.unlink(missing_ok=True)

                    reset_cleaning_steps(db, dataset_id)
                    db.query(ColumnMapping).filter(ColumnMapping.dataset_id == dataset_id).delete()

                    existing.name = Path(dl_filename).stem
                    existing.original_filename = dl_filename
                    existing.file_size_bytes = size_bytes
                    existing.encoding = encoding
                    existing.delimiter = delimiter
                    existing.row_count = int(df.shape[0])
                    existing.col_count = int(df.shape[1])
                    existing.original_path = str(target_path)
                    existing.profile_json = profile
                    existing.status = "ready"
                    existing.source_type = "google_drive"
                    existing.source_file_id = file_id
                    existing.source_url = source_url
                    existing.checksum_sha256 = sha256_hex
                    existing.is_default = True
                    existing.last_synced_at = now_utc
                    existing.last_sync_error = None
                    existing.cache_status = "fresh"
                    dataset = existing
                else:
                    dataset_id = default_dataset_id(file_id)
                    target_path = safe_resolve_path(settings.originals_dir, f"{dataset_id}_{dl_filename}")
                    os.replace(str(temp_path), str(target_path))
                    temp_path = None
                    dataset = Dataset(
                        id=dataset_id,
                        name=Path(dl_filename).stem,
                        original_filename=dl_filename,
                        file_size_bytes=size_bytes,
                        encoding=encoding,
                        delimiter=delimiter,
                        row_count=int(df.shape[0]),
                        col_count=int(df.shape[1]),
                        original_path=str(target_path),
                        profile_json=profile,
                        status="ready",
                        source_type="google_drive",
                        source_file_id=file_id,
                        source_url=source_url,
                        checksum_sha256=sha256_hex,
                        is_default=True,
                        last_synced_at=now_utc,
                        last_sync_error=None,
                        cache_status="fresh",
                    )
                    db.add(dataset)

                db.flush()
                for m in suggested_mappings:
                    db.add(ColumnMapping(dataset_id=dataset.id, **m))
                db.commit()
                db.refresh(dataset)
                invalidate_dataset_cache(dataset.id)
                _CHECKED_THIS_BOOT = True

                _prewarm_overview_cache(db, dataset.id)
                _set_state(
                    status="ready",
                    stage="dashboard_ready",
                    message="Dashboard ready.",
                    dataset_id=dataset.id,
                    filename=dataset.original_filename,
                    row_count=dataset.row_count,
                    col_count=dataset.col_count,
                    checksum_sha256=dataset.checksum_sha256,
                    cache_status="fresh",
                    stale=False,
                    error=None,
                    last_synced_at=now_utc.isoformat(),
                )
                return get_default_dataset_status_snapshot()

            except Exception as sync_exc:
                logger.warning("Google Drive synchronization failed: %s", sync_exc)
                if has_valid_cache and existing is not None:
                    existing.last_sync_error = str(sync_exc)
                    existing.cache_status = "stale_fallback"
                    db.commit()
                    _CHECKED_THIS_BOOT = True
                    _prewarm_overview_cache(db, existing.id)
                    _set_state(
                        status="degraded",
                        stage="dashboard_ready",
                        message=f"Google Drive sync failed; using cached dataset ({existing.original_filename}).",
                        dataset_id=existing.id,
                        filename=existing.original_filename,
                        row_count=existing.row_count,
                        col_count=existing.col_count,
                        checksum_sha256=existing.checksum_sha256,
                        cache_status="stale_fallback",
                        stale=True,
                        error=str(sync_exc),
                        last_synced_at=existing.last_synced_at.isoformat() if existing.last_synced_at else None,
                    )
                    return get_default_dataset_status_snapshot()

                _set_state(
                    status="error",
                    stage="failed",
                    message=str(sync_exc),
                    cache_status="error",
                    stale=False,
                    error=str(sync_exc),
                )
                return get_default_dataset_status_snapshot()

        finally:
            if temp_path is not None and temp_path.exists():
                temp_path.unlink(missing_ok=True)
            db.close()


def ensure_default_dataset_async(force_refresh: bool = False) -> Dict[str, Any]:
    """Start idempotent Google Drive initialization (synchronous on Vercel serverless to avoid frozen threads)."""
    global _INIT_THREAD

    if os.environ.get("VERCEL"):
        return sync_default_dataset(force_refresh=force_refresh, make_active_default=True)

    with _STATE_LOCK:
        running = _INIT_THREAD is not None and _INIT_THREAD.is_alive()
        current_status = _STATE.get("status")

    if running:
        return get_default_dataset_status_snapshot()

    if not force_refresh and current_status in ("ready", "degraded"):
        # Verify dataset still exists in DB/disk
        db = database.SessionLocal()
        try:
            ds = _find_default_dataset(db)
            if ds and ds.original_path and Path(ds.original_path).exists():
                return get_default_dataset_status_snapshot()
        finally:
            db.close()

    _set_state(
        status="initializing",
        stage="initializing_analytics",
        message="Initializing analytics...",
        error=None,
    )
    t = threading.Thread(
        target=sync_default_dataset,
        kwargs={"force_refresh": force_refresh, "make_active_default": True},
        daemon=True,
        name="gdrive-default-init",
    )
    _INIT_THREAD = t
    t.start()
    return get_default_dataset_status_snapshot()

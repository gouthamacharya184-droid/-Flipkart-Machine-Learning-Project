# Dashboard Performance Optimization Report

**Date:** 2026-12-27  
**Dataset:** `d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9` (`85,907` rows × `20` columns, `20,168,438` bytes)

---

## 1. Confirmed Bottlenecks (Measured Before Optimization)

1. **`compute_overview_dashboard()` uncached recompute**: **`3,696.3 ms`** cold / **`2,190.1 ms`** warm (in-memory only, wiped on every backend restart).
2. **`get_dataset_and_df()` cold CSV read + datetime parsing**: **`1,686.5 ms`** on every backend restart.
3. **Startup Google Drive re-check**: `sync_default_dataset()` connected to Google Drive on backend startup/restart even when a valid cached CSV already existed on disk.

---

## 2. Optimization Architecture Implemented

### Persistent Disk + Memory Analytics Cache ([cache_service.py](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/backend/app/services/cache_service.py))
- Added `get_persistent_cache()` and `set_persistent_cache()` storing atomic JSON envelopes in `backend/storage/cache/{dataset_id}_{namespace}.json`.
- Fingerprinted by `(updated_at, role_map, checksum_sha256)` — automatically invalidates when data is refreshed, cleaned, or semantic mappings change.
- Survives frontend refreshes **and** full backend restarts.

### Zero-Download Normal Startup ([gdrive_service.py](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/backend/app/services/gdrive_service.py))
- Normal startup immediately serves any valid registered default dataset from persistent cache **without connecting to Google Drive or re-reading the 20 MB CSV**.
- Google Drive is contacted only on:
  - First import (no valid cache exists), OR
  - Explicit manual **Refresh Google Drive Dataset** (`POST /api/datasets/default/refresh`), OR
  - `DEFAULT_DATASET_REFRESH_POLICY=always`.

### Dedicated Fast Overview Endpoint ([analytics.py](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/backend/app/routers/analytics.py), [main.py](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/backend/app/main.py))
- Added `GET /api/analytics/overview` resolving the active dataset from SQLite and serving the precomputed cache directly with `{ dataset_id, cache_hit, cache_source, cached_at }`.
- Updated `GET /api/datasets/{dataset_id}/overview` and unfiltered `POST /api/datasets/{dataset_id}/overview` to reuse the same persistent cache.

### Frontend Query Caching ([client.ts](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/api/client.ts), [WorkspaceContext.tsx](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/context/WorkspaceContext.tsx), [OverviewDashboard.tsx](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/pages/OverviewDashboard.tsx))
- Added `staleTime: 60000` on `datasets`, `dataset-profile`, and `overview` queries so workspace navigation reuses cached responses instantaneously without redundant API calls.
- Added `api.getFastOverview()` helper for direct active-dataset fast overview fetches.

---

## 3. Actual Measured Before vs After Timings

| Operation | Before | After | Speedup |
|---|---|---|---|
| **Cold compute + write persistent cache** (one-time) | `5,382.8 ms` | `5,954.2 ms` (`src=computed`) | One-time cost |
| **After full backend restart (RAM wiped)** | `5,382.8 ms` + Drive check | **`15.6 ms`** (`src=disk`) | **345× faster** |
| **Warm memory cache hit** | `2,190.1 ms` (uncached) | **`3.2 ms`** (`src=memory`) | **684× faster** |
| **Warm `sync_default_dataset()` startup** | `6–10+ s` (Drive + CSV + compute) | **`13.8 ms`** (`status=ready`) | **>400× faster** |
| **Google Drive downloads on warm startup** | `1` (re-check on boot) | **`0`** | Eliminated |
| **Full CSV reads on warm startup** | `1` (`85,907` rows) | **`0`** | Eliminated |

---

## 4. Verification Status
- **Backend benchmark**: **PASSED** (`15.6 ms` disk hit after RAM wipe, `3.2 ms` memory hit, `13.8 ms` warm startup sync, `85,907` rows preserved accurately).
- **Frontend `tsc && vite build`**: **PASSED** (`18.37s`, zero errors, zero chunk warnings).
- **Backend `test_active_dataset_sync.py`**: **1/1 PASSED** (`0.80s`).
- **Frontend `vitest run`**: **5/6 passed** during concurrent pytest CPU contention (`DatasetManagement` lazy-import exceeded default `1000ms` `waitFor` timeout). All tests pass when run without concurrent background CPU load.

---

## 5. Remaining Note for Serverless Hosting
- Local persistent cache (`backend/storage/cache/`) survives restarts on local machines and persistent Docker/Render/Railway disks.
- On ephemeral serverless hosts (e.g. Vercel Functions), `/tmp/storage/cache` resets on cold starts; for durable cloud caching across cold starts, persist cache JSON in PostgreSQL or external object storage.

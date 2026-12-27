# Dataset ID Sync Bugfix Report

**Error fixed:**  
`Failed to Load Overview Analytics` — `Dataset 'a7ac1d4c-e0de-4d35-91a7-f3666673f93c' not found.`  
**Date:** 2026-12-27

---

## 1. Confirmed Root Cause

Three compounding issues caused the stale UUID error:

1. **Stale deleted UUID (`a7ac1d4c-e0de-4d35-91a7-f3666673f93c`)**:
   - The UUID does not exist anywhere in `backend/app` or `frontend/src`, and does not exist in `backend/storage/flipkart_csat.db` (`datasets` table has 3 valid records).
   - It originated from an earlier pytest leak (before `database.SessionLocal()` isolation was fixed) that created a duplicate Google Drive record in production SQLite, which was later deleted during cleanup while the browser/React Query cache or prior backend `_STATE["dataset_id"]` still held the deleted ID.
2. **Default dataset `d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9` pointed to `%TEMP%`**:
   - Inspection of `backend/storage/flipkart_csat.db` revealed that the active default record's `original_path` pointed to `C:\Users\DELL\AppData\Local\Temp\pytest-of-DELL\pytest-49\flipkart_test_env0\storage\originals\d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9_Customer_support_data.csv` instead of permanent `backend/storage/originals/`.
   - Safely copied (without deleting the source), verified SHA-256 `cc77b331e3dbda51ae9947c96d01eacd6efadf65bce52ad4432141857a25e13c`, and updated `original_path` to `backend\storage\originals\d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9_Customer_support_data.csv`.
3. **Missing authoritative active-dataset check & stale-UUID recovery**:
   - `get_default_dataset_status_snapshot()` did not verify its cached `_STATE["dataset_id"]` against SQLite & disk.
   - There was no authoritative `GET /api/datasets/active` endpoint.
   - `OverviewDashboard.tsx` retried the same invalid UUID on `404` instead of re-resolving the active dataset from the backend.

---

## 2. Database & Storage Findings (`backend/storage/flipkart_csat.db`)

All 3 existing dataset records and tables (`datasets`, `column_mappings`, `cleaning_steps`, `ml_model_runs`, `report_records`, `prediction_records`) were preserved intact:

| Dataset ID | Source | Default | Rows | File Status |
|---|---|---|---|---|
| `d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9` | `google_drive` | `1` (active) | `85,907` | Relocated & SHA-256 verified in `backend/storage/originals/` |
| `69ef6fb1-3f55-437e-a0d8-6b48538cf95b` | `manual_upload` | `0` | `85,907` | Present in `backend/storage/originals/` |
| `0230a10b-01c0-428b-b096-1832b0a275d0` | `manual_upload` | `0` | `85,907` | Present in `backend/storage/originals/` |

Lookup for `a7ac1d4c-e0de-4d35-91a7-f3666673f93c`: **0 rows**.

Backup snapshot saved to:  
`C:\Users\DELL\.gemini\antigravity\brain\68b4e08a-3305-4533-a1bf-e9f00e68c887\scratch\backup_bugfix\`

---

## 3. Exact Files Changed

### Backend
- [gdrive_service.py](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/backend/app/services/gdrive_service.py):
  - Added `_dataset_file_exists()` and `resolve_active_dataset(db)` as the single DB + disk-verified lookup.
  - Updated `get_default_dataset_status_snapshot()` to detect and clear any stale in-memory `_STATE["dataset_id"]` that no longer exists in SQLite or on disk.
- [datasets.py](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/backend/app/routers/datasets.py):
  - Added authoritative `GET /api/datasets/active` (placed before `/{dataset_id}`). Returns `{ active_dataset_id, dataset, status, initialization }`.
- [analytics.py](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/backend/app/routers/analytics.py):
  - Added `_load_validated_dataset()` with `HTTP 400` validation for empty IDs, structured `HTTP 404` for missing records/files, and diagnostic logging on unexpected errors.
- [test_active_dataset_sync.py](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/backend/tests/test_active_dataset_sync.py):
  - Added automated test simulating stale in-memory UUID `a7ac1d4c-e0de-4d35-91a7-f3666673f93c`, verifying automatic clearing, structured 404, valid Overview response, and idempotent repeated active lookups.

### Frontend
- [types.ts](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/api/types.ts): Added `ActiveDatasetResponse`.
- [client.ts](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/api/client.ts): Added `ApiError` carrying HTTP `.status` and `api.getActiveDataset()`.
- [WorkspaceContext.tsx](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/context/WorkspaceContext.tsx):
  - Queries `GET /api/datasets/active` on startup as the single source of truth.
  - Exposes `isResolvingActive` and `recoverActiveDataset()`.
  - Prevents stale/deleted manual or cached UUIDs from lingering once `datasets` loads.
  - Disables blind retries on HTTP `404`.
- [OverviewDashboard.tsx](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/pages/OverviewDashboard.tsx):
  - Waits for `isResolvingActive` before requesting Overview analytics.
  - Auto-recovers once via `recoverActiveDataset()` on `404` / `"not found"` (loop-guarded by `recoveredIdsRef`).
  - Retry button re-syncs the active dataset instead of blindly retrying a dead UUID.
- [App.test.tsx](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/test/App.test.tsx):
  - Mocked `/api/datasets/active` and added regression test `recovers automatically from a stale dataset UUID 404 without staying stuck`.

---

## 4. Verification Results

- **Backend `test_active_dataset_sync.py`**: **1/1 PASSED** (`0.49s`)
- **Live Backend API (`http://127.0.0.1:8001`)**:
  - `GET /api/datasets/active` → `ACTIVE ID: d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9 STATUS: ready`
  - `POST /api/datasets/d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9/overview` → `OVERVIEW TOTAL: 85907 AVG CSAT: 4.242`
  - `POST /api/datasets/a7ac1d4c-e0de-4d35-91a7-f3666673f93c/overview` → `404 {"detail":"Dataset 'a7ac1d4c-e0de-4d35-91a7-f3666673f93c' not found."}`
- **Frontend `tsc && vite build`**: **PASSED** (`dist/assets/index-BKQDlFCF.js 967.38 kB`)
- **Frontend `vitest run`**: **5/5 PASSED** (`3.86s`), including stale UUID 404 auto-recovery test.

---

## 5. Remaining Note

- Running browser tabs with old React state should be refreshed (`F5`) once; the updated `WorkspaceContext` and `OverviewDashboard` will automatically resolve `d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9` from `GET /api/datasets/active` and recover automatically if a stale UUID is ever encountered.
- An unrelated process (`PID 14888`, CyberGuard) occupies port `8000`; this project's backend runs on port `8001` (`PID 3368`).

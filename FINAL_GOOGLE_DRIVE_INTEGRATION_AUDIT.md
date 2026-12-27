# Final Google Drive Integration & Live Analytics Audit

**Project:** Flipkart Customer Service Satisfaction Analytics & Prediction Platform  
**Audit Date:** 2026-12-27  
**Google Drive File ID:** `1EaAhfF8_HV2mAvyXHdERI1pguwtrYoLg`  
**Direct Download Endpoint:** `https://drive.google.com/uc?export=download&id=1EaAhfF8_HV2mAvyXHdERI1pguwtrYoLg`

---

## 1. Summary of Architecture Changes

### Backend
- **Configuration (`backend/app/config.py`, `.env.example`)**:
  - Added server-side settings: `DEFAULT_DATASET_SOURCE`, `GOOGLE_DRIVE_FILE_ID`, `AUTO_INITIALIZE_DEFAULT_DATASET`, `DEFAULT_DATASET_MAX_SIZE_MB` (50 MB), `DEFAULT_DATASET_CACHE_ENABLED`, `DEFAULT_DATASET_REFRESH_POLICY` (`check_on_startup`), `GOOGLE_DRIVE_TIMEOUT_SECONDS` (60s), and `GOOGLE_DRIVE_RETRY_COUNT` (3).
- **Database Migration (`backend/app/models.py`, `backend/app/database.py`)**:
  - Added nullable/defaulted metadata columns to `datasets`: `source_type`, `source_file_id`, `source_url`, `checksum_sha256`, `is_default`, `last_synced_at`, `last_sync_error`, and `cache_status`.
  - Implemented idempotent `_ensure_dataset_columns()` in `init_db()` so existing SQLite/PostgreSQL databases retain all prior datasets, mappings, cleaning steps, and ML model artifacts cleanly.
- **Google Drive Streaming & Persistent Cache Service (`backend/app/services/gdrive_service.py`)**:
  - Streams CSV in 64 KB chunks via `httpx.Client(follow_redirects=True)` with exponential backoff retries (`1.5s`, `3.0s`), configurable timeouts, max-size abort, HTML/permission/404/empty-file rejection, virus-scan interstitial form support, and incremental SHA-256 checksum computation.
  - Performs full-file validation & profiling on a temp file before atomic `os.replace()` into `backend/storage/originals/`.
  - Preserves dataset ID, mappings, and trained ML models when SHA-256 checksum matches the cached default dataset.
  - Falls back to last known valid cached CSV (`status="degraded"`, `stale=True`, `cache_status="stale_fallback"`) if Google Drive becomes unreachable.
  - Protected by `_INIT_LOCK` and single-thread idempotency so React StrictMode double-mounts or concurrent browser tabs never launch duplicate downloads.
- **Endpoints (`backend/app/routers/datasets.py`, `backend/app/main.py`)**:
  - `GET /api/datasets/default/status`: live backend stage & cache snapshot (triggers idempotent startup initialization if `idle`).
  - `POST /api/datasets/default/refresh`: checks/refreshes Google Drive source.
  - `POST /api/datasets/default/restore`: restores/activates the configured Google Drive default dataset.
  - FastAPI lifespan starts background idempotent initialization automatically without blocking API startup.
- **Analytics Enhancements (`backend/app/services/analytics_service.py`, `backend/app/services/eda_service.py`, `backend/app/utils/stats_helpers.py`)**:
  - Fixed `dayfirst`-aware fast datetime parsing (`parse_datetime_series`) for Indian/Flipkart `DD/MM/YYYY HH:MM` timestamps.
  - Fixed Pandas 2.2 `.dt.to_period("ME")` -> `.dt.to_period("M")` error.
  - Added LRU in-memory DataFrame & analytics cache (`cache_service.py`) bringing repeat 85,907-row queries down to ~1.8s–3.6s.
  - Added `unique_orders` KPI and ranked sample-guarded `agent_performance` chart to Overview Dashboard.

### Frontend
- **Automatic Initialization (`frontend/src/context/WorkspaceContext.tsx`, `frontend/src/api/client.ts`, `frontend/src/api/types.ts`)**:
  - Polls `/api/datasets/default/status` until `ready` / `degraded` / `error` and automatically selects the default Google Drive dataset across all workspaces.
- **Removed Old Manual Upload Landing Screen**:
  - Removed `"Upload a Customer Service CSV to Begin"` and `"Go to Dataset Management"` from `OverviewDashboard.tsx`.
  - Replaced initial loading/error states across Overview, EDA, CSAT Intelligence, Cleaning, ML Lab, Prediction Studio, AI Insights, and Reports with `StartupSyncCard` displaying exact real backend stages (`Initializing analytics`, `Connecting to Google Drive`, `Downloading dataset`, `Validating CSV`, `Profiling columns`, `Preparing analytics`, `Loading visualizations`, `Dashboard ready`) with no fabricated progress percentages, plus actionable Error + **Retry Google Drive Sync** controls.
- **Dataset Management (`frontend/src/pages/DatasetManagement.tsx`)**:
  - Added **Default Google Drive Source & Cache** panel showing File ID, filename, dataset ID, dimensions, last sync timestamp, SHA-256 checksum, cache status badge, **Refresh Dataset**, and **Restore Default Dataset** buttons.
  - Preserved manual CSV upload, replacement, upload history, profiling, semantic mapping editor, and preview table.

---

## 2. Verified Real Google Drive Dataset Facts

- **Redirect verified:** `303 See Other` → `https://drive.usercontent.google.com/download?id=1EaAhfF8_HV2mAvyXHdERI1pguwtrYoLg&export=download` (`200 OK`)
- **File size:** `20,168,438` bytes (~19.23 MB)
- **SHA-256 checksum:** `cc77b331e3dbda51ae9947c96d01eacd6efadf65bce52ad4432141857a25e13c`
- **Encoding:** `utf-8-sig`
- **Shape:** `85,907` rows × `20` columns
- **Exact 20-column header verified:**
  `Unique id`, `channel_name`, `category`, `Sub-category`, `Customer Remarks`, `Order_id`, `order_date_time`, `Issue_reported at`, `issue_responded`, `Survey_response_Date`, `Customer_City`, `Product_category`, `Item_price`, `connected_handling_time`, `Agent_name`, `Supervisor`, `Manager`, `Tenure Bucket`, `Agent Shift`, `CSAT Score`
- **Canonical default DB record:** `d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9` (`source_type='google_drive'`, `is_default=1`)

---

## 3. Bugs Caught & Fixed During Real-Source Testing

1. **ASCII Encoding Trap on Real 20 MB CSV (`csv_profiler.py`, `gdrive_service.py`)**:
   - The first 512 KB chunk was pure 7-bit ASCII, causing `charset_normalizer` to select `ascii`, which crashed later on byte `0xe9` in the full file.
   - Fixed by promoting `ascii`/`us-ascii` to `utf-8`, checking full downloaded temp bytes during validation, and adding encoding fallback retries in `load_csv_from_path()`.
2. **Test DB Isolation Binding (`gdrive_service.py`)**:
   - Replaced `from app.database import SessionLocal` with `database.SessionLocal()` so test overrides cleanly isolate database writes.
3. **Pandas 2.2 Period Frequency Crash (`analytics_service.py`, `eda_service.py`)**:
   - Fixed `.dt.to_period("ME")` → `.dt.to_period("M")`.
4. **DD/MM/YYYY Ambiguous Date Parsing (`stats_helpers.py`)**:
   - Added fast `dayfirst`-detecting vectorized `parse_datetime_series()` so Indian Flipkart timestamps (`01/08/2023`..`31/08/2023`) parse accurately to August 2023 instead of scrambling across Jan–Dec.

---

## 4. Automated Test Results

- **Google Drive Integration (`backend/tests/test_gdrive_integration.py`)**: **2/2 PASSED**
  - `test_gdrive_rejects_html_403_404_empty_and_oversize` — PASSED
  - `test_real_google_drive_download_cache_fallback_and_restore` — PASSED (verified real 85,907-row download, exact 20-column schema, independent Pandas KPI match, EDA, CSAT Intelligence, persistent caching, retry + offline stale-cache fallback, manual upload isolation, and restore default)
- **Full Backend Pytest (`backend/tests/`)**: **12/12 PASSED** (`153.02s`), including end-to-end platform flow, ML pipeline leakage/training/prediction, cleaning/formula-injection protection, EDA/filters, analytics, and real Google Drive download/cache/fallback/restore.
- **Frontend TypeScript, Production Build & Vitest (`frontend/`)**:
  - `tsc && vite build` — **PASSED** (`dist/assets/index-*.js` built cleanly)
  - `vitest run` (`src/test/App.test.tsx`) — **4/4 PASSED** (Overview KPI rendering, no old upload landing screen, startup loading stage UI, Prediction Studio ML guard, global filter/reset)

---

## 5. Known Limitations & Pending Live Browser Verification

- **Live Chrome DevTools Screenshots**: Not yet captured in this session because Chrome remote debugging (`chrome://inspect/#remote-debugging`) was not enabled (`DevToolsActivePort` missing). Once Chrome remote debugging is enabled, open `http://localhost:5173` to verify live rendered screenshots of Overview Dashboard, EDA, Visualization Builder, and Customer Satisfaction Intelligence.
- **Backend Pre-existing Port 8000 Listener**: Default API port is set to `8001` to avoid colliding with an existing process on port `8000`.
- **Bundle Size Note**: Vite warns about a single minified chunk > 500 kB (`965 kB`), which is non-blocking; route-level code splitting can be added as a future optimization.

---

## 6. Exact Startup Commands

1. **Backend (from project root)**:
   ```powershell
   python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8001 --reload
   ```
2. **Frontend (second terminal, from project root)**:
   ```powershell
   cd frontend
   npm run dev
   ```
3. **Open in browser**: `http://localhost:5173`

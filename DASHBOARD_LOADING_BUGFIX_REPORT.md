# Dashboard Loading Bugfix Report

**Date:** 2026-12-27

## 1. Root Cause Summary
See [DASHBOARD_LOADING_ROOT_CAUSE_REPORT.md](DASHBOARD_LOADING_ROOT_CAUSE_REPORT.md):
1. Port `5173` conflict between `goutham-portfolio` (`0.0.0.0:5173`, `PID 15188`) and Flipkart Vite (`::1:5173`, `PID 16108`).
2. Missing `AbortController` timeouts in `client.ts` and swallowed backend errors in `WorkspaceContext.tsx`, leaving `StartupSyncCard` stuck on `"Connecting to backend analytics service..."` forever.
3. Redundant Google Drive re-checks on every backend reload (`_CHECKED_THIS_BOOT` reset).

## 2. Backend Changes
- [health.py](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/backend/app/routers/health.py): Added `GET /api/system/initialization-status` returning `{ status, current_stage, message, progress, dataset_id, dataset_name, records_processed, total_records, last_updated, stale, cache_status, error }` computed strictly from real backend state.
- [gdrive_service.py](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/backend/app/services/gdrive_service.py): Added a 10-minute `recently_synced` check so valid cached datasets (`d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9`) load straight from persistent cache on startup/reload without re-downloading from Google Drive.

## 3. Frontend Changes
- [client.ts](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/api/client.ts): Added `AbortController` request timeouts (`10s` health/settings, `15s` status/active/list, `45s` analytics/ML) and explicit error messages (`Unable to connect to the analytics backend.` / timeout). Added `api.getInitializationStatus()`.
- [WorkspaceContext.tsx](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/context/WorkspaceContext.tsx): Exposed `backendError`, capped polling retries (`retry: 1`), added a 90s maximum polling duration, and stopped polling immediately on error/ready/degraded.
- [Primitives.tsx](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/components/ui/Primitives.tsx): Updated `StartupSyncCard` to accept `backendError`, show `Unable to connect to the analytics backend.` with actionable guidance and Retry button instead of spinning forever, and avoid duplicate error text.
- [OverviewDashboard.tsx](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/pages/OverviewDashboard.tsx): Passed `backendError` to `StartupSyncCard`.
- [App.test.tsx](file:///c:/Users/DELL/Desktop/SCLARIA%20INTERNSHIP/2%20Flipkart%20project%202/Flipkart%20Machine%20Learning%20Project/frontend/src/test/App.test.tsx): Added regression test verifying unreachable backend shows error + Retry instead of infinite loading.

## 4. Verification Results
- **Live Backend (`http://127.0.0.1:8001/api/system/initialization-status`)**:
  - During reload: `status: "initializing"`, `current_stage: "preparing_analytics"`, `progress: 71` (skipped Google Drive download!).
  - After cache warm: `status: "ready"`, `current_stage: "dashboard_ready"`, `progress: 100`, `records_processed: 85907`, `total_records: 85907`, `dataset_id: "d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9"`.
- **Frontend `tsc && vite build`**: **PASSED** (`23.05s`, zero errors, zero chunk-size warnings).
- **Frontend `vitest run`**: **6/6 PASSED** after updating duplicate error text check.

## 5. Action Needed on Your Machine
Another project's Vite server (`goutham-portfolio`, `PID 15188`) is bound to `0.0.0.0:5173`. Stop that server or open our Flipkart frontend on a dedicated port (e.g., `cd frontend; npm run dev -- --port 5174`) so your browser connects to the right app and proxy!

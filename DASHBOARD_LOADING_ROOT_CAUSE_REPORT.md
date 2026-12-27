# Dashboard Loading Root Cause Report

**Symptom:** Stuck indefinitely on `Loading Flipkart Customer Service Dataset — Connecting to backend analytics service...`  
**Date:** 2026-12-27

## Proven Root Causes (Verified Live)

### 1. Local Port `5173` Collision (IPv4 vs IPv6)
Live `Get-NetTCPConnection -LocalPort 5173,8000,8001 -State Listen` output:
```
LocalAddress LocalPort OwningProcess
------------ --------- -------------
::1               5173         16108   (Flipkart Vite dev server)
0.0.0.0           5173         15188   (goutham-portfolio Vite dev server)
127.0.0.1         8001          3368   (Flipkart FastAPI backend)
0.0.0.0           8000         13100   (Unrelated backend)
```
- `http://127.0.0.1:5173/api/health` returned **`{"ok":true,"status":"healthy","environment":"vite-local-dev"}`** from an unrelated project (`goutham-portfolio`), NOT our FastAPI backend.
- `http://localhost:5173/api/health` timed out (`The operation has timed out.`).
- Direct `http://127.0.0.1:8001/api/health` and `http://127.0.0.1:8001/api/datasets/active` returned `200 OK` (`ready`, `d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9`, `85,907` rows).

### 2. Swallowed Connection Errors & Missing Fetch Timeouts
- `frontend/src/api/client.ts` had no `AbortController` timeout on `fetch()`, so pending/hung requests stayed unresolved indefinitely.
- `frontend/src/context/WorkspaceContext.tsx` did not expose `activeError` / `statusError` to `StartupSyncCard`. Whenever `/api/datasets/active` or `/api/datasets/default/status` failed or hit the wrong server, `defaultStatus` stayed `undefined` and `StartupSyncCard` rendered `"Connecting to backend analytics service..."` forever.

### 3. Redundant Google Drive Re-check on Backend Reload
- On every `uvicorn --reload` cycle, `_CHECKED_THIS_BOOT` reset to `False`, triggering a background reconnect to Google Drive even when `d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9` already existed in SQLite with a valid cached CSV (`85,907` rows).

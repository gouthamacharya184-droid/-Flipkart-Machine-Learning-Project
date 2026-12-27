# Deployment Status

**Status:** **`WORKING`**  
**Root Cause:** Ephemeral `/tmp/storage/flipkart_csat.db` on Vercel serverless previously generated random `uuid.uuid4()` IDs per container (`bb16ceee-...`, `ef24e54e-...`, `8fdc010e-...`), and 404 responses did not include `code: "DATASET_NOT_FOUND"` or `active_dataset_id` for single-step recovery.  
**Frontend URL:** `https://flipkart-machine-learning-project.vercel.app`  
**Backend URL:** `https://flipkart-csat-api.vercel.app`  
**Stable Default Dataset ID:** `efcd85d6-a2e9-5c4b-9843-e42aede9598d`  
**Code Fix Commit:** `6457d28`

## Fixes Applied
- **Backend (`890116f`, `6457d28`):**
  - Deterministic UUIDv5 `default_dataset_id()` derived from `GOOGLE_DRIVE_FILE_ID` (`efcd85d6-a2e9-5c4b-9843-e42aede9598d`).
  - Cold-start serverless auto-hydration in `datasets.py` and `analytics.py` when `VERCEL=1`.
  - Custom `DatasetNotFoundError` handler in `main.py` returning flat JSON:
    `{"detail": "Dataset '<id>' not found.", "code": "DATASET_NOT_FOUND", "active_dataset_id": "<current id>"}`.
  - Added `GET /api/datasets/{dataset_id}` summary endpoint.
- **Frontend (`6457d28`):**
  - Versioned localStorage key `csat.activeDataset.v2` (ignores any old cached IDs).
  - Single-step self-healing retry in `frontend/src/api/client.ts` on `404` with `code: "DATASET_NOT_FOUND"` and `active_dataset_id` (retried once, no loop).

## Environment Variables Set (Names Only — No Values)
- **Backend (`flipkart-csat-api`):** `APP_ENV`, `CORS_ORIGINS`, `STORAGE_DIR`, `CACHE_DIR`, `DEFAULT_DATASET_SOURCE`, `GOOGLE_DRIVE_FILE_ID`, `AUTO_INITIALIZE_DEFAULT_DATASET`
- **Frontend (`flipkart-machine-learning-project`):** `VITE_API_BASE_URL`

## Verification Table

| Check | Result | Evidence |
|---|---|---|
| Local `npm run build` | **PASS** | `tsc && vite build` passed in `17.45s` |
| Local `vitest run` | **PASS** | `6/6` passed (`3.70s` tests), including stale UUID `404` recovery |
| Local `pytest tests/test_active_dataset_sync.py` | **PASS** | `1 passed in 0.45s` (asserts `code` & `active_dataset_id`) |
| Live `GET /api/datasets/active` | **PASS** | `200` — `active_dataset_id: "efcd85d6-a2e9-5c4b-9843-e42aede9598d"` |
| Live `GET /api/datasets/bb16ceee-...` | **PASS** | `404` — `{"detail":"Dataset 'bb16ceee-c5d2-4605-8b9d-da2e1b380fcf' not found.","code":"DATASET_NOT_FOUND","active_dataset_id":"efcd85d6-a2e9-5c4b-9843-e42aede9598d"}` |
| Live `GET /api/datasets/bb16ceee-.../overview` | **PASS** | `404` — `{"detail":"Dataset 'bb16ceee-c5d2-4605-8b9d-da2e1b380fcf' not found.","code":"DATASET_NOT_FOUND","active_dataset_id":"efcd85d6-a2e9-5c4b-9843-e42aede9598d"}` |
| Live frontend proxy `GET /api/analytics/overview` | **PASS** | `200` (`933 ms`) — `total_interactions: 85907`, `unique_orders: 67675` |
| Live Chrome visual walkthrough (Phase 6 steps 3–6) | **NOT RUN** | Chrome remote debugging disabled locally; API recovery & JS unit test verified |

## Optional Production Recommendation
Attach **Neon Postgres** on `flipkart-csat-api` (Vercel Dashboard → **Storage → Marketplace → Neon Postgres**) so manual uploads, cleaning steps, and ML models persist permanently across cold starts.

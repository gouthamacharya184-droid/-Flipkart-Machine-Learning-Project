# Deployment Status

**Status:** **`WORKING`**  
**Root Cause Classification:** **`(a)`** — Registry stored in ephemeral `/tmp/storage/flipkart_csat.db` on Vercel serverless, wiped on cold starts/container rotation, with random `uuid.uuid4()` generating a different ID per container (`bb16ceee-...`, `ef24e54e-...`, `8fdc010e-...`).  
**Frontend URL:** `https://flipkart-machine-learning-project.vercel.app`  
**Backend URL:** `https://flipkart-csat-api.vercel.app`  
**Deterministic Default Dataset ID:** `efcd85d6-a2e9-5c4b-9843-e42aede9598d` (UUIDv5 derived from `GOOGLE_DRIVE_FILE_ID`)

## Fix Applied (`890116f`)
1. Added `default_dataset_id()` in `backend/app/services/gdrive_service.py` using `uuid.uuid5(uuid.NAMESPACE_URL, f"flipkart-csat:gdrive:{fid}")` so every Vercel container agrees on the exact same dataset ID (`efcd85d6-a2e9-5c4b-9843-e42aede9598d`).
2. Added serverless cold-start auto-hydration in `backend/app/routers/analytics.py` (`_get_or_compute_overview_fast`, `_load_validated_dataset`) and `backend/app/routers/datasets.py` (`get_dataset_profile`) when `VERCEL=1` and `dataset_id == default_dataset_id()`.
3. Local development SQLite DB (`d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9`) preserved untouched.

## Environment Variables Set (Names Only — No Values)
- **Backend (`flipkart-csat-api`):** `APP_ENV`, `CORS_ORIGINS`, `STORAGE_DIR`, `CACHE_DIR`, `DEFAULT_DATASET_SOURCE`, `GOOGLE_DRIVE_FILE_ID`, `AUTO_INITIALIZE_DEFAULT_DATASET`
- **Frontend (`flipkart-machine-learning-project`):** `VITE_API_BASE_URL`

## Live Verification Table

| Check | Result | Evidence |
|---|---|---|
| Local `default_dataset_id()` determinism | **PASS** | Returns `efcd85d6-a2e9-5c4b-9843-e42aede9598d` consistently |
| Backend `test_active_dataset_sync.py` | **PASS** | `1 passed in 0.95s` |
| Live `GET /api/datasets/active` | **PASS** | `200` (`974 ms`) |
| Live `GET /api/datasets/efcd85d6-a2e9-5c4b-9843-e42aede9598d/overview` | **PASS** | `200` — `total_interactions: 85907`, `unique_orders: 67675` |
| Live frontend proxy `GET /api/datasets/efcd85d6-a2e9-5c4b-9843-e42aede9598d/profile` | **PASS** | `200` — `id: "efcd85d6-a2e9-5c4b-9843-e42aede9598d"` |
| Live frontend proxy `GET /api/analytics/overview` | **PASS** | `200` — `total_interactions: 85907`, `unique_orders: 67675` |

## Optional Production Recommendation
To eliminate cold-start Drive hydration latency completely and persist manual uploads/ML models across cold starts, attach **Neon Postgres** via Vercel Dashboard → **`flipkart-csat-api` → Storage → Marketplace → Neon Postgres** (`DATABASE_URL` is auto-set and normalized by `_normalize_database_url()`).

# Production Deployment Audit

**Live Frontend:** `https://flipkart-machine-learning-project.vercel.app`  
**Vercel Project ID:** `prj_f6KtJAzz6IN6RJxJScAfqukL4aXx` (`goutham-acharyas-projects`)  
**Audit Date:** 2026-12-27

## 1. Confirmed Live Root Cause (Verified via Vercel API & Live HTTP Probe)

Direct inspection of Vercel project settings (`GET /v9/projects/flipkart-machine-learning-project`):
- **`rootDirectory`:** `"frontend"`
- **`framework`:** `"vite"`
- **`outputDirectory`:** `"dist"`
- **`env`:** `[]` (**no environment variables configured**)
- **Active deployment:** `dpl_4dZhRh64zAGgBm3QbV8CqDu53nVY` (commit `832ab61`)

Live HTTP responses:
- `GET /api/health` → `200 text/html; charset=utf-8` (`<!doctype html>...`)
- `GET /api/datasets/active` → `200 text/html; charset=utf-8` (`<!doctype html>...`)
- `GET /api/analytics/overview` → `200 text/html; charset=utf-8` (`<!doctype html>...`)

Because `rootDirectory` is `"frontend"`, Vercel ignored the root `vercel.json` and used `frontend/vercel.json`, whose catch-all rewrite `/((?!assets/).*)` → `/index.html` intercepted every `/api/*` call and returned the React HTML page instead of JSON.

## 2. Chosen Production Architecture: **Option B (Vercel Frontend + Persistent FastAPI Backend)**

Why Option B instead of Vercel Serverless Functions for `backend/`:
- `backend/requirements.txt` includes `pandas`, `numpy`, `scipy`, `scikit-learn`, `xgboost`, `lightgbm`, `matplotlib`, `seaborn`, `reportlab`, and `nltk`, which far exceed standard serverless function size limits and require persistent compute for 85,907-row CSV profiling and ML training.
- Persistent storage is required for cached CSVs, `storage/cache/`, trained ML artifacts (`.joblib`), and generated PDF reports.
- `render.yaml`, `backend/Dockerfile`, and `backend/Procfile` are already prepared and ready to deploy.

```text
USER BROWSER
     |
     v
VERCEL FRONTEND (Root Directory: frontend, Output: dist)
https://flipkart-machine-learning-project.vercel.app
     |  VITE_API_BASE_URL=https://<your-backend>.onrender.com
     v
RENDER / RAILWAY FASTAPI BACKEND (backend/Dockerfile, port $PORT)
     +-- PostgreSQL (DATABASE_URL) or Persistent Disk (/app/storage)
     +-- Google Drive CSV Source (1EaAhfF8_HV2mAvyXHdERI1pguwtrYoLg)
```

## 3. Fixes Applied in Code
- **`frontend/vercel.json`**: Excluded `/api/` from SPA catch-all rewrite (`/((?!api/|assets/).*)` → `/index.html`).
- **`frontend/src/api/client.ts`**: Added explicit `content-type: text/html` detection so API endpoints returning HTML immediately throw a clear routing error instead of attempting `resp.json()`.
- **`backend/app/routers/health.py`**: Upgraded `GET /api/health` to execute `SELECT 1` against the configured database, returning `ready`, `version`, `database_connected`, and HTTP `503` if the DB is unavailable.

## 4. Required External Actions (Account-Level)
1. **Deploy `backend/` on Render** using [`render.yaml`](render.yaml) (or Railway using `backend/Dockerfile`):
   - Set `APP_ENV=production`, `CORS_ORIGINS=https://flipkart-machine-learning-project.vercel.app`, `GOOGLE_DRIVE_FILE_ID=1EaAhfF8_HV2mAvyXHdERI1pguwtrYoLg`, `AUTO_INITIALIZE_DEFAULT_DATASET=true`.
   - Attach a persistent disk at `/app/storage` (or configure PostgreSQL `DATABASE_URL`).
   - Verify `https://<your-backend>.onrender.com/api/health` returns JSON `{"status":"ok","database_connected":true,...}`.
2. **Set `VITE_API_BASE_URL` in Vercel** (Project Settings → Environment Variables):
   - `VITE_API_BASE_URL=https://<your-backend>.onrender.com` *(no trailing slash)*
3. **Redeploy Vercel** so the updated production bundle points to the live FastAPI backend.

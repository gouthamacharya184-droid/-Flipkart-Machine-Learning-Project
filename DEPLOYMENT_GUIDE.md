# Deployment Guide

This platform uses a **split production architecture**:
- **Frontend (`frontend/`)** → **Vercel** (React + TypeScript + Vite SPA, output `dist/`).
- **Backend (`backend/`)** → **Persistent Python Container Host** (Render, Railway, Fly.io, or Docker) with PostgreSQL (`DATABASE_URL`).

> **Why not deploy the FastAPI backend inside Vercel Serverless?**  
> Vercel Serverless Functions have strict execution timeouts, ephemeral `/tmp` storage, and package-size caps that are incompatible with streaming 20 MB CSV ingestion, 85,907-row Pandas profiling, Scikit-learn/XGBoost model training, and persistent SQLite storage.

---

## Part 1 — Deploy the Backend (Render Example)

1. Push the repository to GitHub (see `GITHUB_PUSH_REPORT.md`).
2. Create a **PostgreSQL** database in Render (or Neon / Supabase / Railway) and copy its connection string.
3. In Render, click **New → Blueprint** and connect `https://github.com/gouthamacharya184-droid/-Flipkart-Machine-Learning-Project.git`.  
   Render automatically detects [`render.yaml`](render.yaml) (which builds `backend/Dockerfile`, exposes port `8001`, and monitors `/api/health`).
4. Set the required environment variables in Render:
   - `APP_ENV=production`
   - `DATABASE_URL=postgresql+psycopg2://...` *(if using PostgreSQL, add `psycopg2-binary>=2.9.9` to `backend/requirements.txt`)*
   - `STORAGE_DIR=/app/storage` *(attach a persistent disk at `/app/storage` so cached CSVs, ML models, and PDF reports persist across redeploys)*
   - `GOOGLE_DRIVE_FILE_ID=1EaAhfF8_HV2mAvyXHdERI1pguwtrYoLg`
   - `AUTO_INITIALIZE_DEFAULT_DATASET=true`
   - `CORS_ORIGINS=https://<your-vercel-app>.vercel.app` *(exact origin, no trailing slash)*
5. Verify the deployed health check:
   ```bash
   curl https://<your-backend-domain>/api/health
   ```
   Expected: `{"status": "ok", ...}`.

---

## Part 2 — Deploy the Frontend on Vercel

1. Go to [vercel.com/new](https://vercel.com/new) and import `gouthamacharya184-droid/-Flipkart-Machine-Learning-Project`.
2. Configure the Vercel project settings:
   - **Root Directory:** `frontend`
   - **Framework Preset:** `Vite`
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
   *(Pre-configured in [`frontend/vercel.json`](frontend/vercel.json), including SPA fallback rewrites so nested routes like `/eda`, `/ml-lab`, and `/prediction` never 404 on refresh.)*
3. Add the **Environment Variable** in Vercel:
   - **Key:** `VITE_API_BASE_URL`
   - **Value:** `https://<your-backend-domain>` *(no trailing slash)*
4. Click **Deploy**.
5. Once Vercel gives you the production URL (e.g. `https://flipkart-csat.vercel.app`), add that exact URL to `CORS_ORIGINS` on your backend host and restart/redeploy the backend.

---

## Part 3 — Post-Deployment Verification Checklist

1. Open the Vercel HTTPS URL in a fresh desktop browser and confirm `/api/datasets/active` resolves automatically and renders live KPIs + charts on the Executive Overview Dashboard.
2. Refresh a nested route (`/eda`, `/intelligence`, `/ml-lab`) to confirm SPA rewrites work without 404s.
3. Verify no console or CORS errors appear in DevTools.
4. Open on a mobile viewport (375px–430px) and verify the navigation drawer, dataset selector, KPI grid, charts, and scrollable tables have zero horizontal overflow.
5. Test Google Drive sync status in **Dataset Management** and confirm manual CSV upload remains functional.
6. Train a model in **ML Laboratory** and test **Prediction Studio** + **Reports & Exports** PDF download.

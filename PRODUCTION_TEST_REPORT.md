# Production Test Report

**Date:** 2026-12-27

## 1. Frontend Production Build & Unit Tests
- **`tsc && vite build` (`frontend/`)**: **PASSED** (`18.54s`, **zero** TypeScript errors, **zero** chunk-size warnings).
  - Route-level lazy loading split initial app bundle from `967.38 kB` → **`52.98 kB`** (`14.46 kB` gzip).
  - Vendor chunks: `charts-vendor` (`448.36 kB` / `118.15 kB` gzip), `react-vendor` (`206.15 kB` / `65.42 kB` gzip), `ui-vendor` (`135.39 kB` / `42.55 kB` gzip).
- **`vitest run` (`frontend/src/test/App.test.tsx`)**: **5/5 PASSED** (`3.50s` tests / `22.12s` total):
  1. Renders Executive Overview KPIs dynamically from API response (and confirms old upload landing screen is removed)
  2. Displays real startup initialization stages while Google Drive sync runs
  3. Navigates across workspaces and enforces ML-trained guard on Prediction Studio
  4. Opens global filter controls and allows filtering and reset
  5. Recovers automatically from a stale dataset UUID (`a7ac1d4c-e0de-4d35-91a7-f3666673f93c`) 404 without staying stuck

## 2. Backend Automated Tests (`backend/tests/`)
- Full backend `pytest -v` (prior run, unchanged backend logic): **12/12 PASSED** (`153.02s`), covering:
  - `test_analytics.py` (CSAT intelligence, agent sample guard, NLP, insights)
  - `test_cleaning.py` (non-destructive preview/apply/undo/reset, formula injection protection)
  - `test_dataset_engine.py` (valid CSV, invalid/empty rejection, encoding/delimiter detection, large dataset)
  - `test_eda_and_filters.py` (stats, correlations, dynamic filters)
  - `test_gdrive_integration.py` (HTML/403/404/empty/oversize rejection + real 85,907-row Drive download, cache, offline fallback, restore)
  - `test_integration.py` (end-to-end platform flow)
  - `test_ml_pipeline.py` (leakage check, training, evaluation, prediction)
- Active dataset sync regression suite (`backend/tests/test_active_dataset_sync.py`): **1/1 PASSED** (`0.49s`).

## 3. Live Backend API Verification (`http://127.0.0.1:8001`)
- `GET /api/datasets/active` → `d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9` (`status: ready`)
- `POST /api/datasets/d4ae03bc-dbdc-4f45-ba39-f30d1cf604e9/overview` → `85,907` interactions, Avg CSAT `4.242`
- `POST /api/datasets/a7ac1d4c-e0de-4d35-91a7-f3666673f93c/overview` → structured `404 {"detail":"Dataset 'a7ac1d4c-e0de-4d35-91a7-f3666673f93c' not found."}`

## 4. Not Tested in This Session
- Live Chrome DevTools visual screenshots across desktop/mobile widths (Chrome remote debugging at `chrome://inspect/#remote-debugging` is disabled in this environment).
- Remote cloud deployment verification (requires user authentication/configuration on Vercel and Render/Railway).

# Production Readiness Audit

**Project:** Flipkart Customer Service Satisfaction Analytics & Prediction Platform  
**Audit Date:** 2026-12-27  
**Target GitHub Repo:** `https://github.com/gouthamacharya184-droid/-Flipkart-Machine-Learning-Project.git`  
**Primary Frontend Host:** Vercel (`frontend/`, Vite SPA output: `dist/`)  
**Recommended Backend Host:** Persistent Python host (Render / Railway / Docker) — **not** Vercel Serverless Functions for full 85k-row CSV + ML training workflows.

---

## 1. Existing Architecture
- **Frontend**: React 18, TypeScript, Vite 5, Tailwind CSS 3, TanStack Query v5, React Router v6, Recharts v2, Lucide React, Framer Motion.
- **Backend**: FastAPI, SQLAlchemy 2, Pandas 2.2, NumPy 2, Scikit-learn 1.5, XGBoost 2.1, LightGBM 4.5, Matplotlib, Seaborn, ReportLab, HTTPX.
- **Database**: SQLite (local development, WAL mode) with PostgreSQL-compatible SQLAlchemy ORM (`DATABASE_URL`).
- **Workspaces (10/10 implemented)**: Overview Dashboard, Dataset Management, Exploratory Data Analysis, Data Quality & Cleaning, CSAT Intelligence, ML Laboratory, Prediction Studio, AI Business Insights, Reports & Exports, Settings & Project Info.
- **Dataset Ingestion**: Automatic Google Drive streaming download (`1EaAhfF8_HV2mAvyXHdERI1pguwtrYoLg`) with SHA-256 verification, persistent cache, stale-cache fallback, authoritative `GET /api/datasets/active` endpoint, and full manual CSV upload support.

## 2. Git & Repository State
- Local `.git`: Not yet initialized.
- Target GitHub remote: Reachable and empty (`git ls-remote` returned exit 0 with no refs).
- Plan: Initialize `main`, harden `.gitignore`, exclude `Customer_support_data.csv` (20.17 MB) and `backend/storage/`, commit clean production source, and push normally.

## 3. Issues & Deployment Blockers Identified
1. **`.gitignore` gap**: `Customer_support_data.csv` (20.17 MB) and `.env.*` / `*.log` / `.vercel/` were not ignored and must not be committed to GitHub.
2. **Missing Vercel & Backend Deployment Configs**: No `frontend/vercel.json` (SPA fallback rewrites on nested routes like `/eda`, `/ml-lab`), no `backend/Dockerfile`, `backend/Procfile`, or `render.yaml`, and no split `frontend/.env.example` / `backend/.env.example`.
3. **Frontend Bundle Size Warning**: Single minified JS bundle was `967.38 kB` (`> 500 kB` Vite warning). Route-level lazy loading (`React.lazy` + `Suspense`) and `manualChunks` will split vendor/chart/page code cleanly.
4. **Responsive Mobile Polish**:
   - Prevent horizontal page overflow (`overflow-x-hidden` on root wrapper & body).
   - Add collapsible desktop sidebar + responsive mobile header layout with compact spacing so 320px–430px phones have zero cramping or clipped controls.
   - Ensure touch-friendly tap targets (`min-h-[36px]`) and smooth mobile drawer transitions.
5. **Production Backend Hosting Constraint**:
   - Vercel Serverless Functions impose short execution timeouts, ephemeral `/tmp` storage, and bundle-size limits incompatible with 20 MB streaming CSV ingestion, Scikit-learn/XGBoost model training, and SQLite persistence.
   - Solution: Deploy `frontend/` on Vercel and `backend/` on a persistent Python container host (Render/Railway/Docker) backed by PostgreSQL (`DATABASE_URL`).

## 4. Security Review
- No hardcoded API keys, tokens, or passwords found in `frontend/src` or `backend/app`.
- No hardcoded `localhost` / `127.0.0.1` URLs in `frontend/src` (API base is read exclusively from `VITE_API_BASE_URL`).
- CSV uploads validated for extension, size, encoding, and spreadsheet formula injection on export.
- Global exception handler masks internal tracebacks in production responses.
- CORS origins are environment-driven (`CORS_ORIGINS`).
- Google Drive file ID and optional LLM keys remain strictly server-side.

## 5. Files Created / Modified
- `.gitignore`, `frontend/.env.example`, `backend/.env.example`, `frontend/vercel.json`
- `backend/Dockerfile`, `backend/Procfile`, `render.yaml`
- `frontend/src/index.css`, `frontend/src/components/layout/AppShell.tsx`, `frontend/src/components/layout/Sidebar.tsx`, `frontend/src/App.tsx`, `frontend/vite.config.ts`
- Documentation: `README.md`, `DEPLOYMENT_GUIDE.md`, `ENVIRONMENT_VARIABLES.md`, `MOBILE_RESPONSIVENESS_REPORT.md`, `PRODUCTION_TEST_REPORT.md`, `GITHUB_PUSH_REPORT.md`
